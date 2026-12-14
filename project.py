"""
project.py
Mini Warehouse Order Fulfillment Simulator

说明：
1. 本文件是整个项目的 backend 核心模块。
2. UI 同学只需要 import 本文件中的函数，不要重写库存、订单、BFS 等业务逻辑
3. 代码按功能分区，并在复杂逻辑处加入中文注释，方便组员理解和展示
4. 运行方式：
   python project.py
"""

from collections import deque
import json



# 1. 自定义异常类 Exception Classes
# 目的：
# - 不要让程序遇到错误就直接崩溃
# - 用清晰的异常类型说明错误原因
# - 方便 UI 层捕获错误后弹窗提示
# - 方便 5 号同学讲 Exception Handling


class WarehouseError(Exception):

    """仓库系统的基础异常类 其他异常都继承它"""

    pass


class InvalidLocationError(WarehouseError):

    """位置非法 例如越界或放在障碍物上"""

    pass


class InsufficientStockError(WarehouseError):

    """库存不足 不能锁定订单。"""

    pass


class InvalidOrderStatusError(WarehouseError):

    """订单状态不允许进行当前操作"""

    pass


class RouteNotFoundError(WarehouseError):

    """BFS 找不到可行路径""" # BFS:广度优先搜索即一层一层往外搜

    pass



# 2. 商品数据模型 Product / FragileProduct
# 这部分主要给 3 号同学讲：
# - Product 是普通商品类
# - FragileProduct 继承 Product，用于展示 OOP inheritance(OOP父类子类那一块)
# - stock 表示真实库存
# - reserved 表示已被订单锁定但还没有出库的库存
# - available_stock = stock - reserved 表示剩余库存 用于防止超卖


class Product:

    """普通商品类。"""

    def __init__(self, sku, name, stock, location): # SKU = Stock Keeping Unit(库存保有单位) 是商品的唯一标识符即商品的身份证号码
        if stock < 0:
            raise WarehouseError("Stock cannot be negative.")

        self.sku = sku
        self.name = name
        self.stock = stock
        self.reserved = 0
        self.location = tuple(location)

    @property # 给 available_stock用 让它像属性一样用 像方法一样算
    def available_stock(self):

        """
        可用库存 = 真实库存 - 已锁定库存

        复杂逻辑解释：
        创建订单时不应该马上扣 stock
        因为订单可能取消，或者还没有完成出库
        所以系统先把商品数量放进 reserved
        这样可以防止其他订单重复使用同一批库存
        """

        return self.stock - self.reserved

    def to_dict(self):

        """把商品对象转换成字典，方便保存为 JSON"""

        return {
            "type": "Product",
            "sku": self.sku,
            "name": self.name,
            "stock": self.stock,
            "reserved": self.reserved,
            "location": list(self.location),
        }

    @classmethod # 工厂方法：接收一个字典(比如从JSON读出来的数据)，自动创建并返回一个Proudct对象
    def from_dict(cls, data):

        """从字典恢复普通商品对象"""

        product = cls(  # cls 等价于Product本身
            sku=data["sku"],
            name=data["name"],
            stock=data["stock"],
            location=tuple(data["location"]),
        )
        product.reserved = data.get("reserved", 0)
        return product

    def __repr__(self): # __repr__ 作用是为了打印时返回字符串而不是存储地址(不理解可以参考ch10的课件)
        return (
            f"Product(sku={self.sku}, name={self.name}, "
            f"stock={self.stock}, reserved={self.reserved}, "
            f"location={self.location})"
        )


class FragileProduct(Product):

    """易碎商品类，继承 Product"""

    def __init__(self, sku, name, stock, location, handling_note="Handle with care"):
        super().__init__(sku, name, stock, location)
        self.fragile = True
        self.handling_note = handling_note

    def to_dict(self):

        """把易碎商品对象转换成字典，方便保存为 JSON"""

        data = super().to_dict()
        data["type"] = "FragileProduct"
        data["fragile"] = self.fragile
        data["handling_note"] = self.handling_note
        return data

    @classmethod
    def from_dict(cls, data):

        """从字典恢复易碎商品对象"""

        product = cls(
            sku=data["sku"],
            name=data["name"],
            stock=data["stock"],
            location=tuple(data["location"]),
            handling_note=data.get("handling_note", "Handle with care"),
        )
        product.reserved = data.get("reserved", 0)
        return product



# 3. 订单数据模型 OrderLine / Order
# 这部分主要给 4 号同学讲：
# - 一个订单 Order 可以包含多个 OrderLine
# - 每个 OrderLine 表示一个 SKU 和数量
# - 订单状态通过 status 字段管理


class OrderLine:

    """订单中的一行商品，例如 P001 x 2""" # P001 x 2 这个编号就是SKU是商品的唯一标识符

    def __init__(self, sku, quantity):
        if quantity <= 0:
            raise WarehouseError("Order quantity must be positive.")

        self.sku = sku
        self.quantity = quantity

    def to_dict(self):
        return {
            "sku": self.sku,
            "quantity": self.quantity,
        }

    @classmethod
    def from_dict(cls, data):
        return cls(
            sku=data["sku"],
            quantity=data["quantity"],
        )

    def __repr__(self):
        return f"OrderLine(sku={self.sku}, quantity={self.quantity})"


class Order:

    """订单类"""

    CREATED = "CREATED"
    RESERVED = "RESERVED"
    PACKED = "PACKED"
    SHIPPED = "SHIPPED"
    CANCELLED = "CANCELLED"
    RETURNED = "RETURNED"

    def __init__(self, order_id, lines):
        self.order_id = order_id
        self.lines = lines
        self.status = Order.CREATED

    def to_dict(self):
        return {
            "order_id": self.order_id,
            "lines": [line.to_dict() for line in self.lines],
            "status": self.status,
        }

    @classmethod
    def from_dict(cls, data):
        lines = [OrderLine.from_dict(item) for item in data["lines"]]
        order = cls(order_id=data["order_id"], lines=lines)
        order.status = data.get("status", Order.CREATED)
        return order

    def __repr__(self):
        return (
            f"Order(order_id={self.order_id}, "
            f"status={self.status}, lines={self.lines})"
        )



# 4. 仓库类 Warehouse
# 这部分主要给 3 号同学和你自己讲：
# - grid 是二维地图
# - products 是商品字典
# - orders 是订单字典
# - task_log 是操作日志
#
# 地图符号建议：
# S = Start，拣货员起点
# . = Path，可通行区域
# X = Obstacle，障碍物
# P = Product shelf，货架或商品位置


class Warehouse:

    """仓库类，保存地图、商品、订单和日志"""

    def __init__(self, grid):
        if not grid or not grid[0]:
            raise WarehouseError("Warehouse grid cannot be empty.")

        self.grid = grid
        self.products = {}
        self.orders = {}
        self.task_log = []

    def add_log(self, message):

        """记录操作日志，方便 demo 和 debug"""

        self.task_log.append(message)

    def to_dict(self):

        """把整个仓库转换成字典，方便保存为 JSON"""

        return {
            "grid": self.grid,
            "products": {
                sku: product.to_dict()
                for sku, product in self.products.items()
            },
            "orders": {
                order_id: order.to_dict()
                for order_id, order in self.orders.items()
            },
            "task_log": self.task_log,
        }

    @classmethod
    def from_dict(cls, data):

        """从字典恢复仓库对象"""

        warehouse = cls(grid=data["grid"])

        # 恢复 products
        for sku, product_data in data.get("products", {}).items():
            product_type = product_data.get("type", "Product")

            if product_type == "FragileProduct":
                product = FragileProduct.from_dict(product_data)
            else:
                product = Product.from_dict(product_data)

            warehouse.products[sku] = product

        # 恢复 orders
        for order_id, order_data in data.get("orders", {}).items():
            warehouse.orders[order_id] = Order.from_dict(order_data)

        warehouse.task_log = data.get("task_log", [])
        return warehouse



# 5. 仓库地图与商品管理函数
# UI 对应：
# - Add Product 按钮调用 add_product()
# - Search Product 输入框调用 search_product()
# - Restock Product 按钮调用 restock_product()


def validate_location(warehouse, location):

    """
    校验商品位置是否合法

    合法条件：
    1. 坐标不能越界
    2. 坐标不能是障碍物 X
    3. 坐标必须在地图范围内

    注意：
    这里允许商品放在 "." 或 "P" 上
    如果你们想更严格，可以改成只允许放在 "P" 上
    """

    row, col = tuple(location)

    if row < 0 or col < 0:
        raise InvalidLocationError("Location is out of range.")

    if row >= len(warehouse.grid):
        raise InvalidLocationError("Location row is out of range.")

    if col >= len(warehouse.grid[0]):
        raise InvalidLocationError("Location column is out of range.")

    if warehouse.grid[row][col] == "X":
        raise InvalidLocationError("Cannot place product on an obstacle.")

    return True


def add_product(warehouse, sku, name, stock, location, fragile=False):

    """
    添加商品。

    参数：
    warehouse: Warehouse 对象
    sku: 商品编号，例如 P001
    name: 商品名称
    stock: 初始库存
    location: 商品位置，例如 (2, 2)
    fragile: 是否为易碎品

    返回：
    Product 或 FragileProduct 对象
    """

    validate_location(warehouse, location)

    if sku in warehouse.products:
        raise WarehouseError(f"SKU already exists: {sku}")

    if fragile:
        product = FragileProduct(sku, name, stock, location)
    else:
        product = Product(sku, name, stock, location)

    warehouse.products[sku] = product
    warehouse.add_log(f"Product added: {sku}")
    return product


def search_product(warehouse, keyword):

    """
    按 SKU 或商品名称搜索商品
    UI 可以把搜索框内容传进来
    """

    keyword = keyword.lower()
    results = []

    for product in warehouse.products.values():
        if keyword in product.sku.lower() or keyword in product.name.lower():
            results.append(product)

    return results


def restock_product(warehouse, sku, quantity):

    """
    补货函数

    例子：
    restock_product(warehouse, "P001", 5)
    表示给 P001 增加 5 个库存
    """

    if quantity <= 0:
        raise WarehouseError("Restock quantity must be positive.")

    if sku not in warehouse.products:
        raise WarehouseError(f"Product not found: {sku}")

    product = warehouse.products[sku]
    product.stock += quantity

    warehouse.add_log(f"Product restocked: {sku}, quantity={quantity}")
    return product



# 6. 订单状态机 Status Machine
# 这部分主要给 4 号同学讲：
# 订单不是随便改状态，而是有合法路径。
#
# 合法路径：
# CREATED  -> RESERVED
# CREATED  -> CANCELLED
# RESERVED -> PACKED
# RESERVED -> SHIPPED
# RESERVED -> CANCELLED
# PACKED   -> SHIPPED
# PACKED   -> CANCELLED
# SHIPPED  -> RETURNED
#
# CANCELLED 和 RETURNED 是终止状态，不能继续改。


ALLOWED_STATUS_TRANSITIONS = {
    Order.CREATED: {Order.RESERVED, Order.CANCELLED},
    Order.RESERVED: {Order.PACKED, Order.SHIPPED, Order.CANCELLED},
    Order.PACKED: {Order.SHIPPED, Order.CANCELLED},
    Order.SHIPPED: {Order.RETURNED},
    Order.CANCELLED: set(),
    Order.RETURNED: set(),
}


def change_order_status(warehouse, order_id, new_status):

    """
    修改订单状态，并检查状态转换是否合法

    注意：
    这个函数只改状态，不处理库存
    库存变化必须由 reserve_stock、complete_order cancel_order
    return_order 这些业务函数处理
    """

    if order_id not in warehouse.orders:
        raise WarehouseError(f"Order not found: {order_id}")

    order = warehouse.orders[order_id]
    old_status = order.status

    if new_status not in ALLOWED_STATUS_TRANSITIONS.get(old_status, set()):
        raise InvalidOrderStatusError(
            f"Invalid status change: {old_status} -> {new_status}"
        )

    order.status = new_status
    warehouse.add_log(f"Order status changed: {order_id}, {old_status} -> {new_status}")
    return order



# 7. 订单创建、库存锁定、出库、取消、退货
# 这部分是项目最核心的业务逻辑
# 重点讲清楚：
# - create_order 不扣库存
# - reserve_stock 锁定库存
# - complete_order 才真正扣 stock
# - cancel_order 会释放 reserved
# - return_order 会把已出库的库存加回来


def create_order(warehouse, order_id, lines):

    """
    创建订单

    参数 lines 示例：
    [("P001", 2), ("P002", 1)]

    注意：
    创建订单时只记录订单，不扣库存，也不锁定库存
    """

    if order_id in warehouse.orders:
        raise WarehouseError(f"Order already exists: {order_id}")

    order_lines = []

    for sku, quantity in lines:
        if sku not in warehouse.products:
            raise WarehouseError(f"Product not found: {sku}")

        order_lines.append(OrderLine(sku, quantity))

    order = Order(order_id, order_lines)
    warehouse.orders[order_id] = order
    warehouse.add_log(f"Order created: {order_id}")
    return order


def reserve_stock(warehouse, order_id):

    """
    锁定库存

    复杂逻辑解释：
    这里分成两个循环，不要合并成一个循环

    第一个循环：先检查所有商品的 available_stock 是否足够
    第二个循环：确认全部足够之后，再真正增加 reserved

    为什么要这样？
    如果一个订单有 3 个商品：
    - 第 1 个商品库存足够
    - 第 2 个商品库存不足
    如果边检查边 reserved，就会出现第 1 个商品已经锁定，
    但订单整体失败的尴尬情况
    所以必须先全部检查，再统一锁定
    """

    if order_id not in warehouse.orders:
        raise WarehouseError(f"Order not found: {order_id}")

    order = warehouse.orders[order_id]

    if order.status != Order.CREATED:
        raise InvalidOrderStatusError("Only CREATED orders can reserve stock.")

    # 第一轮：只检查，不修改数据
    for line in order.lines:
        product = warehouse.products[line.sku]

        if product.available_stock < line.quantity:
            raise InsufficientStockError(
                f"Not enough available stock for {line.sku}. "
                f"Required={line.quantity}, available={product.available_stock}"
            )

    # 第二轮：确认全部够了，再统一锁定
    for line in order.lines:
        product = warehouse.products[line.sku]
        product.reserved += line.quantity

    change_order_status(warehouse, order_id, Order.RESERVED)
    warehouse.add_log(f"Stock reserved for order: {order_id}")
    return order


def release_reserved_stock(warehouse, order_id):

    """
    释放锁定库存

    使用场景：
    - 订单取消
    - 其他异常流程需要回滚库存锁定
    """

    if order_id not in warehouse.orders:
        raise WarehouseError(f"Order not found: {order_id}")

    order = warehouse.orders[order_id]

    if order.status not in {Order.RESERVED, Order.PACKED}:
        raise InvalidOrderStatusError(
            "Only RESERVED or PACKED orders can release reserved stock."
        )

    for line in order.lines:
        product = warehouse.products[line.sku]
        product.reserved -= line.quantity

        # 防御性检查：理论上不应该小于 0
        if product.reserved < 0:
            product.reserved = 0

    warehouse.add_log(f"Reserved stock released for order: {order_id}")
    return order


def pack_order(warehouse, order_id):

    """
    打包订单

    注意：
    PACKED 只是订单流程状态，不改变库存
    真正扣库存发生在 complete_order()
    """

    return change_order_status(warehouse, order_id, Order.PACKED)


def complete_order(warehouse, order_id):

    """
    完成订单 / 出库发货。

    复杂逻辑解释：
    - 如果订单是 RESERVED，可以先自动进入 PACKED，再进入 SHIPPED
    - 如果订单已经是 PACKED，可以直接 SHIPPED
    - 真正的 stock 扣减发生在这里
    - reserved 也在这里减少，因为锁定库存已经变成实际出库库存
    """

    if order_id not in warehouse.orders:
        raise WarehouseError(f"Order not found: {order_id}")

    order = warehouse.orders[order_id]

    if order.status not in {Order.RESERVED, Order.PACKED}:
        raise InvalidOrderStatusError(
            "Only RESERVED or PACKED orders can be completed."
        )

    # 如果还没有打包，先自动打包，方便 UI 一个按钮完成流程
    if order.status == Order.RESERVED:
        change_order_status(warehouse, order_id, Order.PACKED)

    # 扣减库存
    for line in order.lines:
        product = warehouse.products[line.sku]

        product.stock -= line.quantity
        product.reserved -= line.quantity

        # 防御性检查：避免出现负数
        if product.stock < 0:
            raise WarehouseError(f"Stock became negative for {line.sku}")

        if product.reserved < 0:
            product.reserved = 0

    change_order_status(warehouse, order_id, Order.SHIPPED)
    warehouse.add_log(f"Order completed and shipped: {order_id}")
    return order


def cancel_order(warehouse, order_id):

    """
    取消订单。

    逻辑：
    - CREATED 订单：可以直接取消，因为没有锁库存。
    - RESERVED/PACKED 订单：必须先释放 reserved，再取消。
    - SHIPPED/RETURNED 订单：不能取消。
    """

    if order_id not in warehouse.orders:
        raise WarehouseError(f"Order not found: {order_id}")

    order = warehouse.orders[order_id]

    if order.status in {Order.SHIPPED, Order.RETURNED, Order.CANCELLED}:
        raise InvalidOrderStatusError(
            f"Order in status {order.status} cannot be cancelled."
        )

    if order.status in {Order.RESERVED, Order.PACKED}:
        release_reserved_stock(warehouse, order_id)

    change_order_status(warehouse, order_id, Order.CANCELLED)
    warehouse.add_log(f"Order cancelled: {order_id}")
    return order


def return_order(warehouse, order_id):

    """
    退货

    逻辑：
    - 只有 SHIPPED 的订单可以退货
    - 退货后，把商品数量加回 stock
    - 状态变成 RETURNED
    """

    if order_id not in warehouse.orders:
        raise WarehouseError(f"Order not found: {order_id}")

    order = warehouse.orders[order_id]

    if order.status != Order.SHIPPED:
        raise InvalidOrderStatusError("Only SHIPPED orders can be returned.")

    for line in order.lines:
        product = warehouse.products[line.sku]
        product.stock += line.quantity

    change_order_status(warehouse, order_id, Order.RETURNED)
    warehouse.add_log(f"Order returned: {order_id}")
    return order



# 8. BFS 拣货路径算法
# 这部分主要给 5 号同学讲：
# - BFS = Breadth-First Search，广度优先搜索
# - 因为仓库地图中每一步移动成本一样，所以 BFS 可以找最短路径
# - X 是障碍物，不能通过
# - 如果找不到路径，抛出 RouteNotFoundError


def find_start_location(warehouse):

    """
    在地图中找到 S 起点位置。
    """

    for row_index, row in enumerate(warehouse.grid):
        for col_index, cell in enumerate(row):
            if cell == "S":
                return (row_index, col_index)

    raise WarehouseError("Start location 'S' not found in warehouse grid.")


def is_walkable(warehouse, location):

    """
    判断一个位置是否可以通过

    规则：
    - 越界不可走
    - X 障碍物不可走
    - S、.、P 都可以走
    """

    row, col = location

    if row < 0 or col < 0:
        return False

    if row >= len(warehouse.grid):
        return False

    if col >= len(warehouse.grid[0]):
        return False

    if warehouse.grid[row][col] == "X":
        return False

    return True


def find_shortest_path(warehouse, start, target):

    """
    BFS 寻找从 start 到 target 的最短路径

    参数：
    start: 起点坐标，例如 (0, 0)
    target: 目标坐标，例如 (2, 2)

    返回：
    路径列表，例如 [(0,0), (0,1), (0,2), (1,2), (2,2)]

    复杂逻辑解释：
    queue 里保存两个东西：
    1. current 当前坐标
    2. path 从起点走到 current 的完整路径

    每次从队列左边取出一个位置，然后尝试向上下左右扩展
    因为 BFS 是按层扩展，所以第一次到达 target 时，路径一定是最短的
    """

    start = tuple(start)
    target = tuple(target)

    if not is_walkable(warehouse, start):
        raise InvalidLocationError(f"Start location is not walkable: {start}")

    if not is_walkable(warehouse, target):
        raise InvalidLocationError(f"Target location is not walkable: {target}")

    queue = deque()
    queue.append((start, [start]))

    visited = set()
    visited.add(start)

    # 上、下、左、右四个方向
    directions = [
        (-1, 0),  # up
        (1, 0),   # down
        (0, -1),  # left
        (0, 1),   # right
    ]

    while queue:
        current, path = queue.popleft()

        if current == target:
            return path

        current_row, current_col = current

        for row_change, col_change in directions:
            next_location = (
                current_row + row_change,
                current_col + col_change,
            )

            if not is_walkable(warehouse, next_location):
                continue

            if next_location in visited:
                continue

            visited.add(next_location)
            queue.append((next_location, path + [next_location]))

    raise RouteNotFoundError(f"No route found from {start} to {target}.")


def generate_pick_route(warehouse, order_id):

    """
    根据订单生成拣货路线

    简化策略：
    - 从 S 起点出发
    - 按订单商品顺序依次去每个商品位置
    - 每一段都用 BFS 找最短路
    - 最后把多段路径拼接成一条完整路线

    注意：
    这不是最优 TSP 路径规划，而是课程项目中足够清晰、可解释的版本
    如果后续想提升，可以加入最近邻算法或 TSP 近似算法
    """

    if order_id not in warehouse.orders:
        raise WarehouseError(f"Order not found: {order_id}")

    order = warehouse.orders[order_id]

    if order.status not in {Order.RESERVED, Order.PACKED}:
        raise InvalidOrderStatusError(
            "Only RESERVED or PACKED orders can generate picking route."
        )

    current_location = find_start_location(warehouse)
    full_route = []

    for line in order.lines:
        product = warehouse.products[line.sku]
        target_location = product.location

        path = find_shortest_path(
            warehouse,
            start=current_location,
            target=target_location,
        )

        # 拼接路径时要避免重复连接点
        # 例如上一段结尾是 (2,2)，下一段开头也是 (2,2)，不能重复加入
        if not full_route:
            full_route.extend(path)
        else:
            full_route.extend(path[1:])

        current_location = target_location

    warehouse.add_log(f"Picking route generated for order: {order_id}")
    return full_route


# 9. JSON 保存和加载
# UI 对应：
# - Save 按钮调用 save_data()
# - Load 按钮调用 load_data()
#
# 作用：
# - 保存 demo 数据
# - 避免上台展示时手动输入太多内容
# - 方便老师检查项目状态


def save_data(warehouse, filename):

    """
    保存仓库数据到 JSON 文件
    """

    data = warehouse.to_dict()

    with open(filename, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=4)

    warehouse.add_log(f"Data saved to file: {filename}")
    return filename


def load_data(filename):
    
    """
    从 JSON 文件加载仓库数据
    """

    with open(filename, "r", encoding="utf-8") as file:
        data = json.load(file)

    warehouse = Warehouse.from_dict(data)
    warehouse.add_log(f"Data loaded from file: {filename}")
    return warehouse


# 10. 辅助打印函数 Demo Helper Functions
# 这些函数不是核心业务逻辑，只是为了命令行 demo 更清楚
# UI 同学可以不用它们


def print_product_table(warehouse):

    """打印商品表。"""

    print("\n--- Product Table ---")
    for product in warehouse.products.values():
        print(
            f"SKU={product.sku}, "
            f"name={product.name}, "
            f"stock={product.stock}, "
            f"reserved={product.reserved}, "
            f"available={product.available_stock}, "
            f"location={product.location}"
        )


def print_order_table(warehouse):
    """打印订单表"""
    print("\n--- Order Table ---")
    for order in warehouse.orders.values():
        line_text = ", ".join(
            f"{line.sku} x {line.quantity}"
            for line in order.lines
        )
        print(
            f"order_id={order.order_id}, "
            f"status={order.status}, "
            f"lines=[{line_text}]"
        )


def create_demo_warehouse():

    """
    创建一个默认仓库，供 main()、测试、UI demo 使用
    """

    grid = [
        ["S", ".", ".", ".", "."],
        [".", "X", "X", ".", "."],
        [".", ".", "P", ".", "."],
        [".", "X", ".", ".", "P"],
        [".", ".", ".", ".", "."],
    ]

    return Warehouse(grid)


# 11. main() 演示入口
# 课程要求 project.py 中必须包含 main()
# 运行 python project.py 时，会执行下面的 demo 流程
#
# Demo 流程：
# 1. 创建仓库
# 2. 添加商品
# 3. 创建订单
# 4. 锁定库存
# 5. 生成 BFS 路径
# 6. 完成订单
# 7. 演示异常处理
# 8. 保存 JSON


def main():

    """命令行 demo，用于证明 backend 可以独立运行"""
    
    print("Mini Warehouse Order Fulfillment Simulator")
    print("Backend demo started.")

    warehouse = create_demo_warehouse()

    # Step 1: 添加商品
    add_product(warehouse, "P001", "Keyboard", 10, (2, 2))
    add_product(warehouse, "P002", "Monitor", 5, (3, 4), fragile=True)
    print_product_table(warehouse)

    # Step 2: 创建订单
    create_order(warehouse, "O001", [("P001", 2), ("P002", 1)])
    print_order_table(warehouse)

    # Step 3: 锁定库存
    reserve_stock(warehouse, "O001")
    print("\nAfter reserve_stock:")
    print_product_table(warehouse)
    print_order_table(warehouse)

    # Step 4: 生成 BFS 拣货路径
    route = generate_pick_route(warehouse, "O001")
    print("\nPicking route for O001:")
    print(route)
    print(f"Total steps: {len(route) - 1}")

    # Step 5: 完成订单，真正扣库存
    complete_order(warehouse, "O001")
    print("\nAfter complete_order:")
    print_product_table(warehouse)
    print_order_table(warehouse)

    # Step 6: 演示异常处理：库存不足
    try:
        create_order(warehouse, "O002", [("P002", 999)])
        reserve_stock(warehouse, "O002")
    except WarehouseError as error:
        print("\nException demo:")
        print(f"Handled error: {error}")

    # Step 7: 保存数据
    save_data(warehouse, "sample_data.json")
    print("\nData saved to sample_data.json")

    # Step 8: 展示日志
    print("\n--- Task Log ---")
    for log in warehouse.task_log:
        print(log)

    print("\nBackend demo completed successfully.")


if __name__ == "__main__":
    main()










