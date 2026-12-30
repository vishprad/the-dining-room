"""
Tests for backend/recommend.py (P1).

Run from the repo root (standard library only, no pytest needed):
    python3 -m unittest tests.test_recommend -v
"""

import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from backend.recommend import recommend, parse  # noqa: E402


def dish(id, name, category, price, is_veg, spice, ingredients, allergens=(), tags=(),
         description="", available=True, servings_left=10):
    return {"id": id, "name": name, "description": description, "category": category,
            "price": price, "is_veg": is_veg, "spice": spice, "tags": list(tags),
            "allergens": list(allergens), "ingredients": list(ingredients),
            "prep_min": 10, "course_default": 1, "available": available,
            "servings_left": servings_left if available else 0}


# Same dishes as the customer page's demo data.
MENU = [
    dish(1, "Paneer Tikka", "starter", 240, True, 3, ["paneer", "yogurt", "capsicum", "onion"],
         ["dairy"], ["grilled", "smoky", "tandoor"], "Chargrilled cottage cheese, smoky tandoori masala",
         servings_left=3),
    dish(2, "Hara Bhara Kebab", "starter", 190, True, 1, ["spinach", "peas", "potato"], [], ["crispy", "light"]),
    dish(3, "Chicken 65", "starter", 280, False, 3, ["chicken", "curry leaves", "chilli"], [], ["crispy", "fried"]),
    dish(4, "Mushroom Chilli Dry", "starter", 220, True, 3, ["mushroom", "capsicum", "soy sauce", "chilli"],
         ["soy"], ["indo-chinese", "wok"]),
    dish(5, "Paneer Butter Masala", "main", 260, True, 2, ["paneer", "tomato", "butter", "cream"],
         ["dairy"], ["creamy", "rich", "comfort"]),
    dish(6, "Chole Masala", "main", 210, True, 2, ["chickpeas", "onion", "tomato"], [], ["hearty", "comfort"]),
    dish(7, "Veg Kolhapuri", "main", 230, True, 3, ["carrot", "beans", "potato", "coconut", "chilli"], [],
         ["fiery", "mixed veg"]),
    dish(8, "Butter Chicken", "main", 340, False, 1, ["chicken", "tomato", "butter", "cream"], ["dairy"],
         ["creamy", "rich", "comfort"]),
    dish(9, "Dal Tadka", "main", 180, True, 1, ["toor dal", "garlic", "cumin"], [], ["light", "comfort"]),
    dish(10, "Butter Roti", "bread", 40, True, 0, ["wheat flour", "butter"], ["gluten", "dairy"], ["tandoor"]),
    dish(11, "Garlic Naan", "bread", 70, True, 0, ["refined flour", "garlic", "butter"], ["gluten", "dairy"],
         ["tandoor"], available=False),
    dish(12, "Gulab Jamun", "dessert", 120, True, 0, ["khoya", "sugar"], ["dairy", "gluten"], ["sweet", "warm"]),
    dish(13, "Masala Chaas", "drink", 80, True, 1, ["yogurt", "cumin"], ["dairy"], ["cooling", "light"]),
]
BY_ID = {d["id"]: d for d in MENU}


def picks(query, menu=MENU):
    result = recommend(query, menu)
    return [BY_ID[r["menu_item_id"]] for r in result["recommendations"]], result


class TestSafetyGuarantees(unittest.TestCase):
    """Properties that must hold for EVERY query: no invented dishes, nothing sold out."""

    QUERIES = [
        "spicy veg under 250", "kuch teekha veg 250 ke andar", "something like a burger",
        "garlic naan", "chicken", "mild", "", "hi", "I'm allergic to nuts", "jain food",
        "veg under 10", "dessert", "no mushrooms", "very spicy non veg", "creamy comfort food",
    ]

    def test_only_real_available_dishes_at_most_three(self):
        for q in self.QUERIES:
            with self.subTest(q=q):
                result = recommend(q, MENU)
                self.assertLessEqual(len(result["recommendations"]), 3)
                for r in result["recommendations"]:
                    self.assertIn(r["menu_item_id"], BY_ID, "invented dish id")
                    self.assertTrue(BY_ID[r["menu_item_id"]]["available"], "recommended a sold-out dish")
                    self.assertTrue(r["reason"])
                self.assertEqual(result["mode"], "rules")

    def test_does_not_modify_menu(self):
        before = copy.deepcopy(MENU)
        recommend("spicy veg under 250 without mushrooms", MENU)
        self.assertEqual(MENU, before)

    def test_dish_selling_out_disappears_from_results(self):
        menu = copy.deepcopy(MENU)
        first, _ = picks("spicy veg starter under 250", menu)
        self.assertIn(1, [d["id"] for d in first])
        menu[0]["available"], menu[0]["servings_left"] = False, 0   # paneer runs out
        after, _ = picks("spicy veg starter under 250", menu)
        self.assertNotIn(1, [d["id"] for d in after])
        self.assertTrue(after, "should suggest an alternative")


class TestDemoQueries(unittest.TestCase):
    def test_spicy_veg_under_250(self):
        dishes, result = picks("I want something spicy and vegetarian under ₹250")
        self.assertTrue(dishes)
        for d in dishes:
            self.assertTrue(d["is_veg"]); self.assertGreaterEqual(d["spice"], 2); self.assertLessEqual(d["price"], 250)
        self.assertIn("Veg ✓", result["recommendations"][0]["reason"])

    def test_demo_query_puts_paneer_tikka_first(self):
        # The exact sentence for the live demo. Paneer Tikka must come first,
        # because the demo's low-stock alert is about paneer.
        dishes, _ = picks("something spicy with paneer, veg, under 250")
        self.assertEqual(dishes[0]["name"], "Paneer Tikka")

    def test_without_mushrooms(self):
        dishes, _ = picks("spicy veg under 250 without mushrooms")
        self.assertTrue(dishes)
        self.assertNotIn(4, [d["id"] for d in dishes])

    def test_hinglish_matches_english(self):
        en = [d["id"] for d in picks("spicy veg under 250")[0]]
        hi = [d["id"] for d in picks("kuch teekha veg chahiye 250 ke andar")[0]]
        self.assertEqual(en, hi)

    def test_mild(self):
        dishes, _ = picks("something mild")
        self.assertTrue(dishes)
        self.assertTrue(all(d["spice"] <= 1 for d in dishes))

    def test_not_spicy_is_mild_not_spicy(self):
        self.assertEqual(parse("not spicy please").get("max_spice"), 1)
        self.assertNotIn("min_spice", parse("not spicy please"))

    def test_non_veg_is_not_veg(self):
        self.assertIs(parse("non veg starter")["veg"], False)
        dishes, _ = picks("non veg")
        self.assertTrue(dishes and all(not d["is_veg"] for d in dishes))

    def test_no_meat_means_veg(self):
        self.assertIs(parse("no meat please")["veg"], True)

    def test_chicken_means_non_veg(self):
        dishes, _ = picks("something with chicken")
        self.assertTrue(dishes and all(not d["is_veg"] for d in dishes))

    def test_category(self):
        dishes, _ = picks("veg dessert")
        self.assertEqual([d["name"] for d in dishes], ["Gulab Jamun"])

    def test_taste_words_rank_higher(self):
        dishes, _ = picks("creamy comfort food veg")
        self.assertEqual(dishes[0]["name"], "Paneer Butter Masala")

    def test_budget_parsing(self):
        for q, price in [("under 300", 300), ("below rs 150", 150), ("200 tak", 200),
                         ("within ₹400", 400), ("max 99", 99), ("for 2 people", None)]:
            with self.subTest(q=q):
                self.assertEqual(parse(q).get("max_price"), price)


class TestEdgeCases(unittest.TestCase):
    def test_sold_out_dish_named(self):
        dishes, result = picks("can I get garlic naan")
        self.assertNotIn(11, [d["id"] for d in dishes])
        self.assertIn("sold out", result["note"])
        self.assertTrue(dishes and all(d["category"] == "bread" for d in dishes))

    def test_allergy_excludes_and_warns(self):
        dishes, result = picks("I am allergic to dairy, something veg")
        self.assertTrue(dishes)
        self.assertTrue(all("dairy" not in d["allergens"] for d in dishes))
        self.assertIn("confirm with staff", result["note"])
        self.assertNotIn("safe", result["note"].lower())

    def test_jain_excludes_root_vegetables(self):
        dishes, _ = picks("jain food")
        for d in dishes:
            self.assertTrue(d["is_veg"])
            self.assertFalse({"onion", "garlic", "potato", "carrot"} & set(d["ingredients"]))

    def test_relaxes_spice_and_says_so(self):
        dishes, result = picks("spicy veg under 100")
        self.assertTrue(dishes)
        self.assertTrue(all(d["is_veg"] and d["price"] <= 100 for d in dishes))
        self.assertIn("relaxed", result["note"])

    def test_never_relaxes_veg(self):
        dishes, _ = picks("veg under 10")
        self.assertTrue(all(d["is_veg"] for d in dishes))

    def test_vague_query_gives_tip(self):
        dishes, result = picks("hi")
        self.assertTrue(dishes)
        self.assertIn("Tip", result["note"])

    def test_empty_menu(self):
        result = recommend("spicy veg", [])
        self.assertEqual(result["recommendations"], [])
        self.assertIn("staff", result["note"])


if __name__ == "__main__":
    unittest.main()
