import sys, os, traceback, base64
sys.path.insert(0, r"D:\视觉抓取\percept")
import vlm

p = r"D:\视觉抓取\_hand_now.jpg"
jpg = open(p, "rb").read()
print("frame bytes:", len(jpg), "base64 len:", len(base64.b64encode(jpg)), flush=True)
# 自由描述，看 GPT 到底看到了什么
prompt = ("请详细描述这张图片里实际看到的内容：有什么物体？有没有人？有没有手或手臂？"
          "手在画面的什么位置（左/右/中/上/下）？是什么姿势？请用中文如实描述你看到的画面，不要猜测。")
try:
    txt, info = vlm.chat_json(jpg, prompt)
    print("GPT_DESCRIBE:", txt, flush=True)
    print("elapsed:", info.get("elapsed"), "usage:", info.get("usage"), flush=True)
except Exception:
    traceback.print_exc()
