"""M3 选角生成（实现层）：基于商业「角色圣经」编译锚点提示词，调图像适配器产出锚点图集并校验。"""
from . import anchors, character


def generate_casting(character_name, image_adapter, voice_key="v1", bible=None):
    bib = bible or character.build_character_bible(character_name)
    prompt = character.compile_anchor_prompt(bib, view="sheet")
    sub = image_adapter.submit({"prompt": prompt})
    result = image_adapter.query(sub["task_id"])
    real_url = sub.get("url") or (result.get("url") if isinstance(result, dict) else None)
    anchor_list = [
        anchors.make_anchor(v, real_url or ("mock/%s_%s" % (character_name, v)))
        for v in ("front", "side", "full_body")
    ]
    ch = character.make_character(character_name, anchor_list, voice_key=voice_key, bible=bib)
    violations = character.validate_character(ch)
    if violations:
        raise ValueError("生成角色卡不合规：%s" % ";".join(violations))
    produced = real_url or (result.get("result", {}).get("object_key", "mock/casting") if isinstance(result, dict) else "mock/casting")
    checkpoint = {"produced_keys": [produced], "anchor_prompt": prompt}
    return ch, checkpoint
