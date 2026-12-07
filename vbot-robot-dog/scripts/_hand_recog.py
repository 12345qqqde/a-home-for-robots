import sys, os, traceback
sys.path.insert(0, r"D:\视觉抓取\percept")
import vlm

p = r"D:\视觉抓取\_hand_now.jpg"
if not os.path.exists(p) or os.path.getsize(p) < 2000:
    print("NO FRAME"); sys.exit()
jpg = open(p, "rb").read()
print("frame bytes:", len(jpg), flush=True)
prompt = (
    "这是一只机器狗摄像头拍到的画面。请判断：\n"
    "1. 画面里有没有人的手或手臂（哪怕只露出一部分也算有）？\n"
    "2. 如果有，手是不是伸向镜头方向（想握手/击掌/打招呼）？\n"
    "3. 如果能看清，伸的是这个人的左手还是右手（按人物自身左右，不是画面左右）？看不清就填 unknown。\n"
    "只输出JSON，不要多余文字：\n"
    '{"hand_present": true或false, "reaching_toward_camera": true或false, '
    '"hand": "left"或"right"或"both"或"unknown"或"none", "confidence": 0到1, '
    '"note": "一句话说明手在画面哪里、什么姿势"}'
)
try:
    txt, info = vlm.chat_json(jpg, prompt)
    print("GPT_RESULT:", txt, flush=True)
    print("elapsed:", info.get("elapsed"), flush=True)
except Exception:
    traceback.print_exc()
