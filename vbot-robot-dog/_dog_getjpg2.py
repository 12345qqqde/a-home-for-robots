import rclpy, time, importlib
rclpy.init()
n = rclpy.create_node('getjpg2')
Srv = getattr(importlib.import_module('camera_msgs.srv'), 'GetJpegImages')
JReq = getattr(importlib.import_module('camera_msgs.msg'), 'JpegRequest')
print('JpegRequest 字段:', JReq.get_fields_and_field_types())
print('JpegResponse 字段:', getattr(importlib.import_module('camera_msgs.msg'),'JpegResponse').get_fields_and_field_types())
cli = n.create_client(Srv, '/get_jpeg_images')
ok = cli.wait_for_service(timeout_sec=12)
print('服务可用:', ok)
if ok:
    req = Srv.Request()
    jr = JReq()
    for f, t in JReq.get_fields_and_field_types().items():
        if t == 'boolean': setattr(jr, f, True)
        elif t in ('string',): setattr(jr, f, '')
    req.request = [jr]
    fut = cli.call_async(req)
    t0 = time.time()
    while not fut.done() and time.time()-t0 < 20:
        rclpy.spin_once(n, timeout_sec=0.2)
    r = fut.result()
    print('结果:', 'None' if r is None else f'{len(r.response)} 张图')
    if r:
        for i, resp in enumerate(r.response[:4]):
            for f in JReq.get_fields_and_field_types():
                pass
            print(f'  [{i}] 字段:', {k: (len(v) if isinstance(v,(bytes,bytearray)) else str(v)[:60])
                                  for k,v in resp.get_fields_and_field_types().items()})
            for f in ('data','image','jpeg','jpeg_data'):
                if hasattr(resp, f):
                    v = getattr(resp, f)
                    if isinstance(v,(bytes,bytearray)) and len(v)>100:
                        open(f'/tmp/dog_real_{i}.jpg','wb').write(v)
                        print(f'     写出 /tmp/dog_real_{i}.jpg ({len(v)} 字节)')
rclpy.shutdown()
