from flask import Flask, render_template, request, jsonify
import json
import os

app = Flask(__name__)
INVENTORY_FILE = "inventory.json"

def load_products():
    if not os.path.exists(INVENTORY_FILE):
        with open(INVENTORY_FILE, "w") as f:
            json.dump({"products": []}, f)
    with open(INVENTORY_FILE, "r") as f:
        return json.load(f)

def save_products(data):
    with open(INVENTORY_FILE, "w") as f:
        json.dump(data, f, indent=2)

def compute_status(qty, min_threshold):
    return "Low Stock" if qty < min_threshold else "OK"

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/products", methods=["GET"])
def get_products():
    data = load_products()
    for p in data["products"]:
        p["status"] = compute_status(p["qty"], p["min_threshold"])
    save_products(data)
    if not data["products"]:
        data["message"] = "No products found. Add your first product!"
    return jsonify(data)

@app.route("/api/products", methods=["POST"])
def add_product():
    body = request.get_json()
    name = body.get("name", "").strip()
    category = body.get("category", "").strip()
    qty = int(body.get("qty", 0))
    min_threshold = int(body.get("min_threshold", 0))
    if not name or not category:
        return jsonify({"error": "Name and Category required"}), 400
    data = load_products()
    new_id = max((p["id"] for p in data["products"]), default=0) + 1
    product = {
        "id": new_id,
        "name": name,
        "category": category,
        "qty": qty,
        "min_threshold": min_threshold,
        "status": compute_status(qty, min_threshold)
    }
    data["products"].append(product)
    save_products(data)
    return jsonify(product), 201

@app.route("/api/products/<int:product_id>", methods=["DELETE"])
def delete_product(product_id):
    data = load_products()
    data["products"] = [p for p in data["products"] if p["id"] != product_id]
    save_products(data)
    return jsonify({"message": "Deleted"})

@app.route("/api/products/<int:product_id>", methods=["PUT"])
def update_qty(product_id):
    body = request.get_json()
    data = load_products()
    for p in data["products"]:
        if p["id"] == product_id:
            p["qty"] = int(body.get("qty", p["qty"]))
            p["status"] = compute_status(p["qty"], p["min_threshold"])
            save_products(data)
            return jsonify(p)
    return jsonify({"error": "Not found"}), 404

if __name__ == "__main__":
    app.run(debug=True)