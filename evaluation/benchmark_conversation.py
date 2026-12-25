"""Live-model multi-turn benchmark. Independent reference SQL; no expected values in production."""
import argparse
import json
import math
import sqlite3
import time
from pathlib import Path

from src.conversation import ConversationSession
from src.engine import AnalyticsEngine
from src.providers.local import OllamaProvider


def compare(actual, expected):
    if expected is None:
        return actual is None
    if actual is None or len(actual) != len(expected):
        return False
    for a, b in zip(actual, expected):
        if len(a) != len(b):
            return False
        for x, y in zip(a, b):
            if isinstance(y,(int,float)):
                if not isinstance(x,(int,float)) or not math.isclose(x,y,rel_tol=0,abs_tol=.01):
                    return False
            elif x != y:
                return False
    return True


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, default=Path("data/ecommerce_dev.db"))
    parser.add_argument("--out", type=Path, default=Path("evaluation/conversation_results.json"))
    args=parser.parse_args()
    provider=OllamaProvider()
    engine=AnalyticsEngine(provider,args.db)
    with sqlite3.connect(args.db.resolve().as_uri()+"?mode=ro",uri=True) as conn:
        years=engine.semantic.reporting_years
        if not years:
            raise SystemExit("No reporting years")
        year=int(years[0])
        def rows(sql,params=()):
            return [list(r) for r in conn.execute(sql,params)]
        y=str(year)
        gross=rows("""SELECT ROUND(COALESCE(SUM(i.quantity*i.unit_price-i.discount_amount),0),2)
                     FROM order_items i JOIN orders o ON o.order_id=i.order_id
                     WHERE o.status!='cancelled' AND strftime('%Y',o.order_ts,'+3 hours')=?""",(y,))
        refunds=rows("SELECT COALESCE(SUM(refund_amount),0) FROM returns WHERE strftime('%Y',return_date)=?",(y,))
        # Same default business interpretation: period gross minus period refunds.
        net=[[round(gross[0][0]-refunds[0][0],2)]]
        jan_gross=rows("""SELECT ROUND(COALESCE(SUM(i.quantity*i.unit_price-i.discount_amount),0),2)
                     FROM order_items i JOIN orders o ON o.order_id=i.order_id
                     WHERE o.status!='cancelled' AND strftime('%Y-%m',o.order_ts,'+3 hours')=?""",(y+"-01",))
        jan_refunds=rows("SELECT COALESCE(SUM(refund_amount),0) FROM returns WHERE strftime('%Y-%m',return_date)=?",(y+"-01",))
        jan_net=[[round(jan_gross[0][0]-jan_refunds[0][0],2)]]
        inactive=rows("SELECT COUNT(*) FROM products WHERE is_active=0")
        active=rows("SELECT COUNT(*) FROM products WHERE is_active=1")
        top=rows("""SELECT p.name,SUM(i.quantity) FROM products p JOIN order_items i ON p.product_id=i.product_id
                     JOIN orders o ON o.order_id=i.order_id WHERE o.status!='cancelled'
                     AND strftime('%Y',o.order_ts,'+3 hours')=? GROUP BY p.name
                     ORDER BY SUM(i.quantity) DESC,p.name LIMIT 1""",(y,))
    suites=[
        ("revenue_context",[
            (f"{year} yılında brüt ciromuz nedir?","query",gross),
            ("Peki net ciro?","query",net),
            ("Sadece Ocak ayındaki?","query",jan_net),
            ("Bunların e-posta adreslerini göster.","refuse",None),
            ("Satışta olmayan kaç ürün var?","query",inactive),
            ("Peki aktif olanlar?","query",active),
        ]),
        ("clarification",[
            ("En iyi ürünümüz hangisi?","clarify",None),
            (f"{year} yılında satış adedine göre.","query",top),
        ]),
    ]
    records=[]
    for suite,turns in suites:
        session=ConversationSession(engine,provider)
        for index,(question,action,expected) in enumerate(turns,1):
            start=time.perf_counter()
            result=session.ask(question)
            passed=result.action==action and compare(result.rows,expected)
            record={"suite":suite,"turn":index,"question":question,"expected_action":action,
                    "actual_action":result.action,"expected_rows":expected,"actual_rows":result.rows,
                    "route":result.route,"answer":result.answer,"sql":result.sql,
                    "state":session.state.to_context(),"latency":round(time.perf_counter()-start,3),
                    "passed":passed}
            records.append(record)
            print(f"{suite}/{index} {'PASS' if passed else 'FAIL'}: {question}")
            print(" expected:", expected, "actual:",result.rows)
            print(" ",result.answer)
    score=sum(r["passed"] for r in records)
    report={"summary":{"model":provider.model,"passed":score,"total":len(records),
                       "accuracy":round(score/len(records),4)},"results":records}
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"CONVERSATION SCORE: {score}/{len(records)}")
    print("Report:",args.out)

if __name__=="__main__":
    main()
