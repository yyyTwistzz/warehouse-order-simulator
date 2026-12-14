"""
server.py -- Web UI bridge for project.py
==========================================
Zero dependencies, stdlib only.
Imports project.py functions ONLY -- never rewrites business logic.

Run: python server.py
Open: http://localhost:8080
"""

import json
import os
import traceback
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

# ---- import backend (NEVER modify project.py) ----
import project

WAREHOUSE = project.create_demo_warehouse()
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


def warehouse_state():
    """Serialize warehouse + computed fields for the frontend."""
    wh = WAREHOUSE
    products = {}
    for sku, p in wh.products.items():
        d = p.to_dict()
        d["available_stock"] = p.available_stock
        d["is_fragile"] = isinstance(p, project.FragileProduct)
        products[sku] = d

    orders = {}
    for oid, o in wh.orders.items():
        d = o.to_dict()
        d["allowed_transitions"] = list(
            project.ALLOWED_STATUS_TRANSITIONS.get(o.status, set())
        )
        orders[oid] = d

    return {
        "grid": wh.grid,
        "products": products,
        "orders": orders,
        "task_log": wh.task_log,
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass  # suppress stdout noise; errors still go to the console

    # ---- helpers ----
    def _send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", 0))
        if not length:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw)

    def _parse_path(self):
        parsed = urlparse(self.path)
        return parsed.path.rstrip("/"), parse_qs(parsed.query)

    def _ok(self, extra=None):
        state = warehouse_state()
        if extra:
            state.update(extra)
        self._send_json(state)

    def _err(self, exc, status=400):
        self._send_json({"error": str(exc), "detail": traceback.format_exc()}, status)

    # ---- routing ----
    def do_GET(self):
        path, qs = self._parse_path()
        try:
            if path == "/api/state":
                self._ok()
            elif path == "/api/product/search":
                keyword = qs.get("q", [""])[0]
                results = project.search_product(WAREHOUSE, keyword)
                self._ok({"search_results": [r.to_dict() for r in results]})
            else:
                self._serve_static(path)
        except Exception as e:
            self._err(e)

    def do_POST(self):
        global WAREHOUSE
        path, qs = self._parse_path()
        try:
            data = self._read_json()

            # ---- product ----
            if path == "/api/product/add":
                loc = data["location"]
                project.add_product(
                    WAREHOUSE, data["sku"], data["name"],
                    data["stock"], (loc[0], loc[1]),
                    fragile=data.get("fragile", False),
                )
                self._ok({"message": f"Product added: {data['sku']}"})

            elif path == "/api/product/restock":
                project.restock_product(WAREHOUSE, data["sku"], data["quantity"])
                self._ok({"message": f"Restocked: {data['sku']} +{data['quantity']}"})

            # ---- order ----
            elif path == "/api/order/create":
                lines = [(item[0], item[1]) for item in data["lines"]]
                project.create_order(WAREHOUSE, data["order_id"], lines)
                self._ok({"message": f"Order created: {data['order_id']}"})

            elif path == "/api/order/reserve":
                project.reserve_stock(WAREHOUSE, data["order_id"])
                self._ok({"message": f"Stock reserved: {data['order_id']}"})

            elif path == "/api/order/pack":
                project.pack_order(WAREHOUSE, data["order_id"])
                self._ok({"message": f"Order packed: {data['order_id']}"})

            elif path == "/api/order/complete":
                project.complete_order(WAREHOUSE, data["order_id"])
                self._ok({"message": f"Order shipped: {data['order_id']}"})

            elif path == "/api/order/cancel":
                project.cancel_order(WAREHOUSE, data["order_id"])
                self._ok({"message": f"Order cancelled: {data['order_id']}"})

            elif path == "/api/order/return":
                project.return_order(WAREHOUSE, data["order_id"])
                self._ok({"message": f"Order returned: {data['order_id']}"})

            elif path == "/api/order/route":
                route = project.generate_pick_route(WAREHOUSE, data["order_id"])
                self._ok({
                    "message": f"Route generated: {data['order_id']}",
                    "route": [list(pos) for pos in route],
                    "steps": len(route) - 1,
                })

            # ---- persistence ----
            elif path == "/api/save":
                filename = data.get("filename", "warehouse_data.json")
                project.save_data(WAREHOUSE, filename)
                self._ok({"message": f"Saved to {filename}"})

            elif path == "/api/load":
                filename = data.get("filename", "warehouse_data.json")
                WAREHOUSE = project.load_data(filename)
                self._ok({"message": f"Loaded from {filename}"})

            elif path == "/api/reset":
                WAREHOUSE = project.create_demo_warehouse()
                self._ok({"message": "Warehouse reset to demo"})

            else:
                self._send_json({"error": f"Unknown endpoint: {path}"}, 404)

        except project.WarehouseError as e:
            self._err(e, 400)
        except Exception as e:
            self._err(e, 500)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    # ---- static files ----
    def _serve_static(self, path):
        if path == "/" or path == "":
            path = "/index.html"
        filepath = os.path.join(STATIC_DIR, path.lstrip("/"))
        if not os.path.abspath(filepath).startswith(os.path.abspath(STATIC_DIR)):
            self.send_response(403)
            self.end_headers()
            return
        if not os.path.isfile(filepath):
            self.send_response(404)
            self.end_headers()
            return

        ext_map = {
            ".html": "text/html", ".css": "text/css", ".js": "application/javascript",
            ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon",
        }
        content_type = ext_map.get(os.path.splitext(filepath)[1], "application/octet-stream")

        with open(filepath, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    os.makedirs(STATIC_DIR, exist_ok=True)
    server = HTTPServer(("0.0.0.0", 8080), Handler)
    print("=" * 60)
    print("  Mini Warehouse Order Fulfillment Simulator")
    print("  Server running at:  http://localhost:8080")
    print("  Press Ctrl+C to stop")
    print("=" * 60)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")


if __name__ == "__main__":
    main()
