import rclpy, time, base64, sys
from rclpy.node import Node
rclpy.init()
n = rclpy.create_node('getjpg')
import importlib
mod = importlib.import_module('camera_msgs.srv')
Srv = getattr(mod, 'GetJpegImages')
print('请求字段:', [f for f in Srv.Request.get_fields_and_field_types().items()])
print('响应字段:', [f for f in Srv.Response.get_fields_and_field_types().items()])
cli = n.create_client(Srv, '/get_jpeg_images')
print('等待服务...', cli.wait_for_service(timeout_sec=10))
req = Srv.Request()
for f in Srv.Request.get_fields_and_field_types():
    t = Srv.Request.get_fields_and_field_types()[f]
    if t == 'boolean': setattr(req, f, True)
fut = cli.call_async(req)
t0 = time.time()
while not fut.done() and time.time()-t0 < 20:
    rclpy.spin_once(n, timeout_sec=0.2)
r = fut.result()
if r is None:
    print('调用失败/超时')
else:
    print('成功返回')
    for f in Srv.Response.get_fields_and_field_types():
        v = getattr(r, f)
        if isinstance(v, (list, tuple)):
            print(f'  {f}: list len={len(v)}')
            for i, item in enumerate(v[:4]):
                if isinstance(item, (bytes, bytearray)):
                    print(f'    [{i}] bytes {len(item)}')
                    open(f'/tmp/dog_img_{i}.jpg','wb').write(item)
                else:
                    print(f'    [{i}] {type(item).__name__} {str(item)[:80]}')
        else:
            print(f'  {f}: {str(v)[:120]}')
rclpy.shutdown()
