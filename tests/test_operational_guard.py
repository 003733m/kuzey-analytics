import pytest
from src.operational_guard import simple_operational_intent
from src.metric_evidence import ranking_limit, status_evidence, availability_evidence, return_metric_hint


@pytest.mark.parametrize("question,metric,filter_name,value", [
    ("2027 Nisan ayında kaç sipariş iptal edildi?", "order_count", "status", "cancelled"),
    ("Mayıs 2025 tarihli siparişlerimizden alıcıya ulaşmış olan kaç tanesi var?", "order_count", "status", "delivered"),
    ("Kataloğumuzda halen müşterilerin satın alabileceği kaç farklı ürün bulunuyor?", "product_count", "product_active", True),
    ("Artık satmadığımız ürünlerin sayısı nedir?", "product_count", "product_active", False),
    ("2025 yılı boyunca iade yoluyla mağazaya geri dönen ürünlerin toplam fiziksel birim sayısı kaç?", "returned_quantity", "refund_basis", "return_date"),
    ("2025 yılında kaç ayrı iade işlemi kaydı açılmış?", "return_count", "refund_basis", "return_date"),
])
def test_operational_intent(question, metric, filter_name, value):
    intent = simple_operational_intent(question)
    assert intent is not None
    assert intent.metric == metric
    assert getattr(intent, filter_name) == value


def test_unknown_scope_never_silently_dropped():
    assert simple_operational_intent("2027 yılında Ankara'daki iptal edilen sipariş sayısı nedir?") is None
    assert simple_operational_intent("İptal edilen ve teslim edilen siparişlerin sayısı kaç?") is None
    assert simple_operational_intent("En çok iptal edilen 5 ürün hangileri?") is None


def test_ranking_language():
    assert ranking_limit("Listenin ilk iki sırasında hangi ürünler var?") == 2
    assert ranking_limit("İlk 5 ürün") == 5


def test_negation():
    assert status_evidence("İptal edilmeyen siparişler") == ("not_cancelled",False)
    assert status_evidence("Teslim edilmemiş siparişler")[1] is True
    assert availability_evidence("Satışta olmayan ürünler") == (False,False)
    assert return_metric_hint("İade oranı nedir?") is None
