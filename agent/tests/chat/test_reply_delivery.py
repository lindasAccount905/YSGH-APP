"""The displayed text and cards must agree even if model rewriting fails."""

import pytest

from utils.reply_delivery import delivered_text, receipt


@pytest.mark.parametrize("question", ["后来呢？", "当时你在哪儿?", "厂还在吗，还是已经变了样。"])
def test_optional_followup_removed_as_whole_sentence(question):
    assert delivered_text("今天路过老厂。", "又路过那家老厂了。" + question, []) == "又路过那家老厂了。"


@pytest.mark.parametrize(
    "reply", ["我在听。需要我帮你记下来吗？", "这件事很重要。你现在安全吗？", "她问「吃饭了吗？」"]
)
def test_necessary_questions_and_quotes_survive(reply):
    assert delivered_text("今天我妈来了。", reply, []) == reply


def test_storage_claims_and_questions_after_a_save():
    assert delivered_text("帮我记下今天在公园散步", "在公园散步。记下了。", ["saved"]) == "在公园散步。"
    assert delivered_text("请记住徽章", "捡到一枚徽章——是路边那种吗？", ["saved"]) == "捡到一枚徽章。"
    assert delivered_text("今天回家", "这话我记了，这次没记上。", ["unknown"]).startswith("这次没收到")
    assert "没有收到保存确认" in delivered_text("请记下蓝天", "我记下了。", [])
    assert "部分" in delivered_text("两条", "都记下了。", ["saved", "unknown"])
    assert "没有重复添加" in delivered_text("同一条", "已保存", ["duplicate"])
    assert "没能写入" in delivered_text("写入", "已保存", ["rejected"])
    assert delivered_text("记住", "", ["saved"]) == ""


def test_only_structured_success_can_make_new_card():
    assert receipt({"success": True, "status": "ok"}) == "saved"
    assert receipt({"success": True, "status": "idempotent"}) == "duplicate"
    assert receipt({"success": "true"}) == "unknown"
    assert receipt({"success": True, "status": "rejected"}) != "saved"
    assert receipt({}) == "unknown"


def test_missing_status_does_not_create_a_new_card():
    assert receipt({"success": True}) == "unknown"
    assert receipt({"success": True, "memory_id": "legacy"}) == "saved"


def test_failed_write_keeps_safety_question():
    assert (
        delivered_text("我很害怕", "我记下了。你现在安全吗？", ["unknown"])
        == "你现在安全吗？这次没收到保存确认，请稍后查看记忆列表。"
    )


def test_claim_without_receipt_and_embedded_object():
    assert "没有收到保存确认" in delivered_text("请记住那枚纽扣", "已保存。", [])
    assert "没有收到保存确认" in delivered_text("请记住那枚纽扣", "我帮你记下了。", [])
    assert delivered_text("今天路过老厂", "还记得它原来是什么样子。", []) == "还记得它原来是什么样子。"
    assert delivered_text("记下蓝色纽扣", "蓝色纽扣——记下了。", ["saved"]) == "蓝色纽扣。"
    assert "没有收到保存确认" in delivered_text("请记住那枚纽扣", "我把这件事记下了。", [])
