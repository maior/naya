"""The library in Python, after `naya build`: python use.py"""
import sys

sys.path.insert(0, "dist/python")
import pricing

print(pricing.bill([{"name": "tea", "price": 450, "count": 2}]))
try:
    pricing.bill([{"name": "cup", "price": 800, "count": 0}])
except pricing.NayaError as e:
    print("refused:", e.value)
try:
    pricing.bill([{"name": "cup", "price": "8.00", "count": 1}])
except TypeError as e:
    print("not an item:", e)
