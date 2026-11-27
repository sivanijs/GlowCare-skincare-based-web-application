from routes.admin import register_admin_routes
from routes.auth import register_auth_routes
from routes.consult import register_consult_routes
from routes.doctor import register_doctor_routes
from routes.planner import register_planner_routes
from routes.seller import register_seller_routes
from routes.shop import register_shop_routes


def register_routes(app):
    register_shop_routes(app)
    register_seller_routes(app)
    register_admin_routes(app)
    register_auth_routes(app)
    register_doctor_routes(app)
    register_planner_routes(app)                                                 
    register_consult_routes(app)
