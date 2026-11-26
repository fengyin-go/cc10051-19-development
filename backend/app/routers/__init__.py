"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import delay_board, resource

# 延误办理视图的固定前缀必须排在 /api/{module} 动态路由之前，
# 否则 delay-board 会被当成模块 key 抢走匹配。
ROUTERS = [delay_board, resource]
