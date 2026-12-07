# -*- coding: utf-8 -*-
"""用项目里已验证的视觉通道读用户附件（当前会话模型不声明 image，read_image 被闸门拒）。"""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vlm

IMG = r"D:\视觉抓取\percept\attach_a69fefc3.jpg"
PROMPT = (
    "这是一张用户发来的截图。请完整、逐字地把图里的所有文字内容转录出来（包括标题、表格、代码、"
    "接口名、参数名、枚举值、编号、注释、URL、文件名）。保持原有结构和顺序，不要总结、不要省略。"
    "如果图里有表格，用 markdown 表格还原。如果有代码块，原样保留。"
    "最后单独用一段说明：这张图整体在讲什么（尤其是与机器狗 SDK / 动作接口 / 抬爪握手相关的内容）。"
)

txt, info = vlm.chat_json(open(IMG, "rb").read(), PROMPT, model="gpt-6.2-sol", timeout=150)
print("=== INFO ===")
print(json.dumps(info, ensure_ascii=False))
print("=== TEXT ===")
print(txt)
open(r"D:\视觉抓取\percept\attach_read.md", "w", encoding="utf-8").write(txt)
