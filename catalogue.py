"""Mustafa Enterprises — Official Product Catalogue & Asset Registry.

Defines approved product categories, verified product metadata, and asset references.
Only registered, approved images may be displayed on the client showcase.
"""

import re
from typing import List, Optional, Dict
from pydantic import BaseModel, Field


class CatalogueImage(BaseModel):
    image_id: str
    title: str
    description: str
    relative_path: str
    is_available: bool = True


class Product(BaseModel):
    product_id: str
    product_name: str
    product_name_urdu: str
    category: str
    keywords: List[str] = Field(default_factory=list)
    verified_description: str
    verified_description_urdu: str
    images: List[CatalogueImage] = Field(default_factory=list)

    @property
    def has_images(self) -> bool:
        return any(img.is_available for img in self.images)

    def get_image(self, image_id: Optional[str] = None) -> Optional[CatalogueImage]:
        available = [img for img in self.images if img.is_available]
        if not available:
            return None
        if image_id:
            for img in available:
                if img.image_id == image_id:
                    return img
        return available[0]


# ---------------------------------------------------------------------------
# Approved Product Catalogue (Mustafa Enterprises — Karachi Expo Centre)
# ---------------------------------------------------------------------------
# Categories:
# 1. Leather belts
# 2. Reversible leather belts
# 3. Fashion PU / girls' belts
# 4. Silicone-dipped drawcords
# 5. Metal-tip drawcords and aglets
# 6. Plastic-tip drawcords
# 7. Custom webbing belts and industrial webbing
#
# NOTE ON ASSETS:
# Images are registered with their client asset path (e.g. /catalogue/...).
# When physical photo assets are placed in `client/public/catalogue/...`,
# set `is_available=True`. If an image is not yet on disk, `is_available=False`
# ensures the UI never attempts to render a broken photograph.
# ---------------------------------------------------------------------------

CATALOGUE_DATA: List[Product] = [
    Product(
        product_id="leather_belts",
        product_name="Genuine Leather Belts",
        product_name_urdu="اصلی لیدر بیلٹس",
        category="Belts",
        keywords=[
            "leather belt", "leather belts", "genuine leather", "formal belt", "formal belts",
            "casual belt", "casual belts", "belt", "belts", "leather",
            "بیلٹ", "بیلٹس", "چمڑے کی بیلٹ", "لیدر بیلٹ", "چمڑا", "لیڈر بیلٹ", "لیزر بیلٹ",
            "लेदर बेल्ट", "बेल्ट", "लेदर", "चमड़े की बेल्ट", "लेदर बेल्ट्स", "बैल्ट", "बैल्ट्स"
        ],
        verified_description="Premium full-grain and top-grain leather belts with custom zinc alloy buckles for formal and casual wear. Manufactured for export and private labels.",
        verified_description_urdu="اعلیٰ کوالٹی اصلی چمڑے کی باضابطہ اور کیژول بیلٹس، مضبوط بکلز اور پائیدار فنشنگ کے ساتھ برآمدی معیار پر تیار کی جاتی ہیں۔",
        images=[
            CatalogueImage(
                image_id="leather_belt_classic",
                title="Classic Formal Leather Belt",
                description="Top-grain black leather belt with brushed silver buckle.",
                relative_path="/catalogue/leather_belts/classic_black.jpg",
                is_available=True
            ),
            CatalogueImage(
                image_id="leather_belt_brown",
                title="Executive Brown Leather Belt",
                description="Burnished edge brown leather belt with matte gunmetal buckle.",
                relative_path="/catalogue/leather_belts/executive_brown.jpg",
                is_available=True
            )
        ]
    ),
    Product(
        product_id="reversible_belts",
        product_name="Reversible Leather Belts",
        product_name_urdu="ریورسیبل لیدر بیلٹس",
        category="Belts",
        keywords=[
            "reversible belt", "reversible belts", "reversible", "dual color belt", "two in one belt",
            "ریورسیبل بیلٹ", "ریورسیبل بیلٹس", "دونوں طرف کی بیلٹ", "ٹو ان ون",
            "रिवर्सिबल बेल्ट", "रिवर्सिबल"
        ],
        verified_description="Dual-sided leather belts featuring a precision 360-degree twist buckle mechanism (black and brown sides in one belt).",
        verified_description_urdu="دو طرفہ ریورسیبل لیدر بیلٹ جس میں گھومنے والا پائیدار بکل لگا ہے، ایک طرف کالا اور دوسری طرف براؤن چمڑا استعمال ہوتا ہے۔",
        images=[
            CatalogueImage(
                image_id="reversible_belt_twist",
                title="Twist-Buckle Reversible Belt",
                description="Dual-sided black/brown leather with rotating buckle.",
                relative_path="/catalogue/reversible_belts/twist_dual.jpg",
                is_available=True
            )
        ]
    ),
    Product(
        product_id="fashion_pu_belts",
        product_name="Fashion PU & Girls' Belts",
        product_name_urdu="فیشن پی یو اور گرلز بیلٹس",
        category="Belts",
        keywords=[
            "pu belt", "pu belts", "fashion belt", "fashion belts", "girls belt", "girls belts",
            "ladies belt", "ladies belts", "skinny belt", "synthetic leather",
            "پی یو بیلٹ", "لیڈیز بیلٹ", "گرلز بیلٹ", "فیشن بیلٹ"
        ],
        verified_description="High-grade synthetic polyurethane (PU) fashion belts in various widths, textures, and contemporary buckle finishes for women's and girls' apparel.",
        verified_description_urdu="جدید فیشن، مختلف چوڑائیوں اور پرکشش رنگوں میں خواتین اور بچیوں کے لیے بہترین کوالٹی پی یو بیلٹس۔",
        images=[
            CatalogueImage(
                image_id="fashion_pu_skinny",
                title="Slim Fashion PU Belt",
                description="Textured PU skinny belt with gold-finish buckle.",
                relative_path="/catalogue/fashion_pu/slim_gold.jpg",
                is_available=True
            )
        ]
    ),
    Product(
        product_id="silicone_drawcords",
        product_name="Silicone-Dipped Drawcords",
        product_name_urdu="سلیکون ڈِپ ڈرا کورڈز",
        category="Drawcords & Trims",
        keywords=[
            "silicone drawcord", "silicone drawcords", "silicone dipped", "rubber tip cord",
            "hoodie string", "hoodie strings", "sweatpant cord", "silicone",
            "drawcord", "drawcords", "draw card", "draw cards", "draw cord", "draw cords",
            "tipping", "drawcard", "drawcards",
            "سلیکون ڈرا کارڈ", "سلیکون ڈِپ", "ہوڈی کی ڈوری", "ڈوری", "ڈرا کارڈ", "ٹپنگ",
            "सिलिकॉन ड्रॉकार्ड", "ड्रॉकार्ड", "डोरी", "ड्रा कार्ड", "टिपिंग", "टेपिंग"
        ],
        verified_description="Braided polyester and cotton drawcords with seamless matte silicone-dipped ends. Water-resistant, flexible, and snag-free for hoodies and activewear.",
        verified_description_urdu="ہوڈیز اور ٹریک سوٹس کے لیے سلیکون ڈِپ ڈوری، ہموار اور میٹ فنشنگ کے ساتھ جو دھلائی میں خراب نہیں ہوتی۔",
        images=[
            CatalogueImage(
                image_id="silicone_drawcord_matte",
                title="Matte Silicone Dipped Drawcord",
                description="Round braided drawcord with color-matched silicone dipped ends.",
                relative_path="/catalogue/silicone_drawcords/matte_black.jpg",
                is_available=True
            )
        ]
    ),
    Product(
        product_id="metal_tip_drawcords",
        product_name="Metal-Tip Drawcords & Aglets",
        product_name_urdu="میٹل ٹپ ڈرا کورڈز اور ایگلٹس",
        category="Drawcords & Trims",
        keywords=[
            "metal tip", "metal tips", "metal aglet", "metal aglets", "metal drawcord", "metal drawcords",
            "brass tip cord", "branded aglets", "metal", "metal tipping", "metal draw card",
            "drawcord metal", "aglet", "aglets",
            "میٹل ٹپ", "میٹل ایگلٹ", "لوہے والی ٹپ", "پیتل کی ٹپ", "میٹل", "دھاتی ٹپ",
            "मेटल टिप", "मेटल", "एगलेट", "धातु की टिप", "मेटल टिपिंग"
        ],
        verified_description="Heavy-duty drawcords with engraved or smooth metal aglets in gunmetal, chrome, antique brass, and matte black electroplated finishes.",
        verified_description_urdu="میٹل ایگلٹس اور دھاتی ٹپس کے ساتھ پائیدار ڈوری، برانڈڈ لوگو اور مختلف الیکٹروپلیٹڈ رنگوں میں دستیاب۔",
        images=[
            CatalogueImage(
                image_id="metal_aglet_cylinder",
                title="Cylindrical Metal Tip Drawcord",
                description="Flat woven drawcord with laser-engraved gunmetal aglets.",
                relative_path="/catalogue/metal_tip_drawcords/cylinder_gunmetal.jpg",
                is_available=True
            )
        ]
    ),
    Product(
        product_id="plastic_tip_drawcords",
        product_name="Plastic-Tip Drawcords",
        product_name_urdu="پلاسٹک ٹپ ڈرا کورڈز",
        category="Drawcords & Trims",
        keywords=[
            "plastic tip", "plastic tips", "heat shrink cord", "clear aglet", "clear aglets",
            "standard drawcord", "plastic drawcord", "plastic drawcords", "plastic", "plastic tipping",
            "پلاسٹک ٹپ", "پلاسٹک ایگلٹ", "سادہ ڈوری", "پلاسٹک",
            "प्लास्टिक टिप", "प्लास्टिक", "प्लास्टिक टिपिंग"
        ],
        verified_description="Standard and heat-sealed clear or color-matched plastic aglet drawcords for sportswear, joggers, and casual garments.",
        verified_description_urdu="اسپورٹس وئیر اور جوگرز کے لیے معیاری ہیٹ سیل پلاسٹک ٹپ ڈوری، ہلکی اور پائیدار۔",
        images=[
            CatalogueImage(
                image_id="plastic_tip_clear",
                title="Clear Sealed Plastic Aglet Drawcord",
                description="Braided cotton-poly drawcord with transparent heat-sealed aglet.",
                relative_path="/catalogue/plastic_tip_drawcords/clear_seal.jpg",
                is_available=True
            )
        ]
    ),
    Product(
        product_id="webbing_belts",
        product_name="Custom Webbing Belts & Industrial Tape",
        product_name_urdu="ویبنگ بیلٹس اور انڈسٹریل ٹیپ",
        category="Webbing",
        keywords=[
            "webbing belt", "webbing belts", "canvas belt", "canvas belts", "tactical belt", "tactical belts",
            "military belt", "military belts", "nylon tape", "polyester webbing", "webbing",
            "ویبنگ بیلٹ", "ویبنگ بیلٹس", "کینوس بیلٹ", "نائیلون پٹی", "فوجی بیلٹ"
        ],
        verified_description="Heavy-duty woven polypropylene, polyester, and nylon webbing belts with quick-release or D-ring buckles, plus industrial harness tapes.",
        verified_description_urdu="مضبوط نائیلون اور پولیسٹر ویبنگ بیلٹس، ملٹری اور اسپورٹس اسٹائل کوئیک ریلیز بکلز اور انڈسٹریل پٹی۔",
        images=[
            CatalogueImage(
                image_id="webbing_tactical",
                title="Heavy-Duty Military Style Webbing Belt",
                description="High-tensile nylon webbing with alloy quick-release buckle.",
                relative_path="/catalogue/webbing_belts/tactical_green.jpg",
                is_available=True
            )
        ]
    ),
]


def _contains_term(text: str, term: str) -> bool:
    """Matches whole words/phrases bounded by whitespace or punctuation across scripts."""
    pattern = r"(?:^|[\s.,!?؟،۔'\"()\-/:;])" + re.escape(term) + r"(?:$|[\s.,!?؟،۔'\"()\-/:;])"
    return re.search(pattern, text) is not None


class CatalogueRegistry:
    """Singleton registry for querying Mustafa Enterprises approved products."""

    def __init__(self, products: Optional[List[Product]] = None):
        self._products_by_id: Dict[str, Product] = {}
        self._products_list: List[Product] = products or CATALOGUE_DATA
        for p in self._products_list:
            self._products_by_id[p.product_id] = p

    def get_product(self, product_id: str) -> Optional[Product]:
        return self._products_by_id.get(product_id)

    def list_products(self) -> List[Product]:
        return list(self._products_list)

    def validate_ids(self, product_id: Optional[str], image_id: Optional[str] = None) -> bool:
        if not product_id or product_id not in self._products_by_id:
            return False
        if image_id is None:
            return True
        prod = self._products_by_id[product_id]
        return any(img.image_id == image_id for img in prod.images)

    def find_by_query(self, query: str) -> Optional[Product]:
        """Matches against product names and keywords using word boundaries, ranking by specificity."""
        if not query:
            return None
        q = query.lower()

        best_match = None
        best_len = 0

        for prod in self._products_list:
            if _contains_term(q, prod.product_id):
                return prod

            pname = prod.product_name.lower()
            if _contains_term(q, pname):
                score = len(pname)
                if score > best_len:
                    best_match, best_len = prod, score

            for kw in prod.keywords:
                if _contains_term(q, kw):
                    score = len(kw)
                    if score > best_len:
                        best_match, best_len = prod, score

        return best_match

    def export_summary_for_agent(self) -> str:
        """Compact summary of products, approved IDs, and descriptions for the Visual Agent."""
        lines = []
        for p in self._products_list:
            img_ids = [img.image_id for img in p.images] or ["(no approved images currently)"]
            lines.append(f"- Product ID: {p.product_id} | Name: {p.product_name} ({p.product_name_urdu})")
            lines.append(f"  Category: {p.category} | Approved Image IDs: {', '.join(img_ids)}")
            lines.append(f"  Description: {p.verified_description}")
        return "\n".join(lines)


# Global singleton instance
catalogue = CatalogueRegistry()