# /// script
# requires-python = ">=3.12"
# dependencies = ["metis-sdk @ https://metis.quantsparkle.cn/sdk/metis_sdk-0.1.2-py3-none-any.whl"]
# ///
"""六只虚构股票的云端 SA 示例；运行前设置 METIS_API_KEY。"""
import os

import numpy as np
from metis_sdk import Optimizer, Qubo, SAParameters

if __name__ == "__main__":
    stocks = ["A 连锁超市", "B 软件公司", "C 国内客运航空公司",
              "D 国际客运航空公司", "E 采油公司", "F 货运航空公司"]

    Q = -2 * np.eye(len(stocks), dtype=np.int64)  # 每选一只股票减 2 分
    Q[2, 3] = Q[3, 2] = 3           # C、D 同选加 6 分
    Q[4, 5] = Q[5, 4] = -3          # E、F 同选减 6 分

    with Optimizer(api_key=os.environ["METIS_API_KEY"]) as sdk:
        result = sdk.sa(Qubo(Q), SAParameters(num_reads=20, rand_seed=42))

    print("选中股票：", "、".join(name for name, bit in zip(stocks, result.values) if bit))
    print("总能量：", result.energy)
