"""电子皮肤 32x32 采集卡协议解析 + 本机 COM 口试读。

协议（来自技术文档）：
  包头标识  3 字节  0xAA 0x10 0x33
  包长度    1 字节  全部长度（包头+数据+校验）
  帧号      1 字节  0-255
  行号      1 字节  0-31
  数据      64 字节 32 点 × 2 字节，16bit 有符号（最高位符号位），高8位在前
  CRC       2 字节 包头+数据都参与校验
  → 每包 72 字节，每帧 32 包 = 2304 字节
  串口 1843200 8N1
"""
import sys
import time
import struct

BAUD = 1843200
MAGIC = b'\xAA\x10\x33'
HDR_LEN = 6          # 3 magic + 1 len + 1 frame + 1 row
DATA_LEN = 64        # 32 points * 2 bytes
CRC_LEN = 2
PKT_LEN = HDR_LEN + DATA_LEN + CRC_LEN   # 72


def parse_voltage(buf):
    """64 字节 → 32 个有符号 16bit 电压值。"""
    vals = []
    for i in range(0, DATA_LEN, 2):
        raw = (buf[i] << 8) | buf[i + 1]
        if raw & 0x8000:
            raw -= 0x10000
        vals.append(raw)
    return vals


def crc16(data, poly=0xA001, init=0xFFFF):
    """Modbus CRC16（常见默认）。若校验不过需试其他多项式。"""
    crc = init
    for b in data:
        crc ^= b
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ poly
            else:
                crc >>= 1
    return crc & 0xFFFF


def find_packets(stream):
    """在字节流里按 magic 对齐切包。"""
    pkts = []
    i = 0
    n = len(stream)
    while i + PKT_LEN <= n:
        j = stream.find(MAGIC, i)
        if j < 0 or j + PKT_LEN > n:
            break
        pkt = stream[j:j + PKT_LEN]
        declared = pkt[3]
        frame_no = pkt[4]
        row_no = pkt[5]
        data = pkt[6:6 + DATA_LEN]
        crc = struct.unpack('<H', pkt[6 + DATA_LEN:6 + DATA_LEN + 2])[0]
        pkts.append({
            'offset': j,
            'declared_len': declared,
            'frame': frame_no,
            'row': row_no,
            'data': data,
            'crc': crc,
            'crc_calc_le': crc16(pkt[:6 + DATA_LEN]),
            'crc_calc_be': crc16(pkt[:6 + DATA_LEN]) >> 8 | (crc16(pkt[:6 + DATA_LEN]) & 0xFF) << 8,
        })
        i = j + PKT_LEN
    return pkts


def main():
    port = sys.argv[1] if len(sys.argv) > 1 else 'COM9'
    secs = float(sys.argv[2]) if len(sys.argv) > 2 else 5.0

    try:
        import serial
    except ImportError:
        print('需要 pyserial：pip install pyserial')
        return 2

    print('打开 %s @ %d 8N1 ...' % (port, BAUD))
    try:
        ser = serial.Serial(port, BAUD, bytesize=8, parity='N',
                            stopbits=1, timeout=0.5)
    except Exception as e:
        print('打开失败:', type(e).__name__, e)
        return 1

    ser.reset_input_buffer()
    buf = bytearray()
    t0 = time.time()
    while time.time() - t0 < secs:
        chunk = ser.read(65536)
        if chunk:
            buf += chunk
    ser.close()

    print('读到 %d 字节 (%.1f KB/s)' % (len(buf), len(buf) / secs / 1024))
    if not buf:
        print('无数据——检查接线/供电/波特率')
        return 1

    print('前 32 字节 hex:', buf[:32].hex(' '))
    magic_pos = buf.find(MAGIC)
    print('magic 0xAA1033 首次出现偏移:', magic_pos)

    pkts = find_packets(bytes(buf))
    print('解析出 %d 个完整包' % len(pkts))
    if not pkts:
        print('未找到合法包——magic 不匹配或波特率不对')
        return 1

    # 声明长度统计
    lens = {}
    for p in pkts:
        lens[p['declared_len']] = lens.get(p['declared_len'], 0) + 1
    print('包长度字段分布:', lens, '(预期 72)')

    # CRC 命中率
    ok_le = sum(1 for p in pkts if p['crc'] == p['crc_calc_le'])
    ok_be = sum(1 for p in pkts if p['crc'] == p['crc_calc_be'])
    print('CRC 命中 (Modbus LE): %d/%d' % (ok_le, len(pkts)))
    print('CRC 命中 (Modbus BE): %d/%d' % (ok_be, len(pkts)))
    if ok_le == 0 and ok_be == 0:
        print('  → CRC 算法不是 Modbus，需试 CCITT/XMODEM 等')
        p0 = pkts[0]
        print('  样本: 声明CRC=0x%04X  算得LE=0x%04X  BE=0x%04X'
              % (p0['crc'], p0['crc_calc_le'], p0['crc_calc_be']))

    # 帧/行覆盖
    frames = sorted(set(p['frame'] for p in pkts))
    rows = sorted(set(p['row'] for p in pkts))
    print('帧号范围: %s  (%d 个不同帧)' % (
        (frames[0], frames[-1]) if frames else 'N/A', len(frames)))
    print('行号范围: %s  (%d 个不同行)' % (
        (rows[0], rows[-1]) if rows else 'N/A', len(rows)))

    # 估算帧率
    if len(frames) > 1:
        span = (frames[-1] - frames[0]) % 256
        if span:
            print('估算帧率: %.1f fps' % (span / secs))

    # 首个完整帧重组
    by_frame = {}
    for p in pkts:
        by_frame.setdefault(p['frame'], {})[p['row']] = p['data']
    full = [f for f, r in by_frame.items() if len(r) == 32]
    print('完整帧(32行齐): %d 个' % len(full))
    if full:
        f = full[0]
        print('帧 %d 电压矩阵 (前 4 行 × 8 列):' % f)
        for row in range(4):
            v = parse_voltage(by_frame[f][row])
            print('  行%02d: %s' % (row, v[:8]))
        allv = []
        for row in range(32):
            allv += parse_voltage(by_frame[f][row])
        print('  全帧: min=%d max=%d mean=%.1f' % (
            min(allv), max(allv), sum(allv) / len(allv)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
