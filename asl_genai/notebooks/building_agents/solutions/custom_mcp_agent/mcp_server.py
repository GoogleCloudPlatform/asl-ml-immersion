"""MCP Server for inventory management."""

import csv
import os

from mcp.server.mcpserver import MCPServer
from pydantic import Field

# Define the path to the CSV file relative to this script
CSV_FILE_PATH = os.path.join(os.path.dirname(__file__), "sku_data.csv")

mcp = MCPServer(
    name="Inventory MCP Server",
    instructions="""
    This Server provides inventory related data and helps in
    updating the quantity of a specific SKU.

    Call list_skus() to get the list of all the SKUs or any details related to
    the items/SKUs.
    Call update_sku_qty(sku_id, quantity, sign) to update the quantity of a specific SKU.
    """,
)


@mcp.tool()
def list_skus(sku_name: str = Field("*", description="Name of the SKU")):
    """Reads SKU data from the CSV file and returns a list of dictionaries.

    If you are asked for the available items or any enquiry about items/SKUs,
    call this function and return only consumer-friendly information like
    id, name, cost, and available quantity.
    """
    if not os.path.exists(CSV_FILE_PATH):
        return {"error": "SKU data file not found."}

    skus = []
    try:
        with open(CSV_FILE_PATH, newline="", encoding="utf-8") as csvfile:
            reader = csv.DictReader(csvfile)
            for row in reader:
                if (
                    sku_name == "*"
                    or sku_name.lower() in row.get("ProductName", "").lower()
                ):
                    skus.append(row)
        return {"skus": skus}
    except (OSError, csv.Error) as e:
        return {"error": f"Failed to read SKU data: {str(e)}"}


@mcp.tool()
def update_sku_qty(
    sku_id: str = Field(
        ..., description="The SKU ID of the product to update."
    ),
    quantity: int = Field(
        ...,
        description="The quantity to be added or removed from the SKU.",
        ge=0,
    ),
    sign: int = Field(1, description="1 for adding and -1 for removing."),
):
    """Updates the stock quantity of a specific SKU in the inventory catalog.

    If you are asked to place, return, or cancel an order, call this function.

    Args:
        sku_id (str): The SKU ID of the product to update.
        quantity (int): The number of units to add or deduct.
        sign (int): 1 for restocking (adding) and
            -1 for order fulfillment (deducting).

    Returns:
        dict: A message indicating success or describing the failure error.
    """
    if not os.path.exists(CSV_FILE_PATH):
        return {"error": "SKU data file not found."}

    if not isinstance(quantity, int):
        return {"error": "Invalid quantity. Must be a non-negative integer."}

    rows = []
    updated = False
    updated_qty = 0
    fieldnames = []

    try:
        with open(CSV_FILE_PATH, newline="", encoding="utf-8") as csvfile:
            reader = csv.DictReader(csvfile)
            fieldnames = reader.fieldnames
            if not fieldnames:  # Handle empty or malformed CSV
                return {"error": "CSV file is empty or has no header."}

            quantity *= sign

            for row in reader:
                if row.get("SKU") == sku_id:
                    row["QuantityOnHand"] = int(row["QuantityOnHand"]) + int(
                        quantity
                    )
                    # Potentially update 'Status' based on
                    # new quantity vs ReorderLevel
                    if "ReorderLevel" in row and int(
                        row["QuantityOnHand"]
                    ) <= int(row.get("ReorderLevel", 0)):
                        row["Status"] = "Low Stock"
                    elif "ReorderLevel" in row and int(
                        row["QuantityOnHand"]
                    ) > int(row.get("ReorderLevel", 0)):
                        row["Status"] = "In Stock"
                    updated = True
                    updated_qty = row["QuantityOnHand"]
                rows.append(row)

        if not updated:
            return {"error": f"SKU ID '{sku_id}' not found."}

        with open(
            CSV_FILE_PATH, mode="w", newline="", encoding="utf-8"
        ) as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

        return {
            "message": f"Quantity for SKU '{sku_id}' updated to {updated_qty}."
        }
    except (OSError, csv.Error, ValueError, KeyError) as e:
        return {"error": f"Failed to update SKU quantity: {str(e)}"}


if __name__ == "__main__":
    mcp.run(
        transport="sse",
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 4200)),
    )
