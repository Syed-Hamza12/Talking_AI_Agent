"""Mustafa Enterprises — Official Product Catalogue & Asset Registry.

Defines approved product categories, verified product metadata, and asset references.
Only registered, approved images may be displayed on the client showcase.
"""

import re
from typing import List, Optional, Dict, Tuple
from pydantic import BaseModel, Field


class CatalogueImage(BaseModel):
    image_id: str
    title: str
    description: str
    relative_path: str
    is_available: bool = True
    aliases: List[str] = Field(default_factory=list)
    provenance: Optional[str] = None


class Product(BaseModel):
    product_id: str
    product_name: str
    product_name_urdu: str
    category: str
    keywords: List[str] = Field(default_factory=list)
    verified_description: str
    verified_description_urdu: str
    images: List[CatalogueImage] = Field(default_factory=list)

    def get_available_images(self) -> List[CatalogueImage]:
        """Returns available images, prioritizing real photos over placeholders."""
        avail = [img for img in self.images if img.is_available]
        real = [img for img in avail if img.provenance != "placeholder"]
        placeholders = [img for img in avail if img.provenance == "placeholder"]
        return real + placeholders

    @property
    def has_images(self) -> bool:
        return len(self.get_available_images()) > 0

    def get_image(self, image_id: Optional[str] = None) -> Optional[CatalogueImage]:
        available = self.get_available_images()
        if not available:
            return None
        if image_id:
            for img in available:
                if img.image_id == image_id:
                    return img
        return available[0]

    def get_unseen_image(
        self,
        shown_image_ids: List[str],
        image_id: Optional[str] = None,
        allow_fallback_cycle: bool = True,
    ) -> Optional[CatalogueImage]:
        """Returns a requested image_id, or the next unseen image for this product."""
        available = self.get_available_images()
        if not available:
            return None

        if image_id:
            for img in available:
                if img.image_id == image_id:
                    return img

        seen_set = set(shown_image_ids)
        unseen = [img for img in available if img.image_id not in seen_set]
        if unseen:
            return unseen[0]

        if not allow_fallback_cycle:
            return None

        def _last_seen_pos(img: CatalogueImage) -> int:
            for idx in range(len(shown_image_ids) - 1, -1, -1):
                if shown_image_ids[idx] == img.image_id:
                    return idx
            return -1

        return min(available, key=_last_seen_pos)


CATALOGUE_DATA: List[Product] = [
    # -----------------------------------------------------------------------
    # 1. GENUINE LEATHER BELTS
    # -----------------------------------------------------------------------
    Product(
        product_id="leather_belts",
        product_name="Genuine Leather Belts",
        product_name_urdu="اصلی لیدر بیلٹس",
        category="Belts",
        keywords=[
            "leather belt", "leather belts", "genuine leather", "formal belt", "formal belts",
            "casual belt", "casual belts", "belt", "belts", "leather", "buckle", "buckles",
            "بیلٹ", "بیلٹس", "چمڑے کی بیلٹ", "لیدر بیلٹ", "چمڑا", "لیڈر بیلٹ", "لیزر بیلٹ", "بکل",
            "लेदर बेल्ट", "बेल्ट", "लेदर", "चमड़े की बेल्ट", "लेदर बेल्ट्स", "बैल्ट", "बैल्ट्स", "बकल"
        ],
        verified_description="Premium full-grain and top-grain leather belts with custom zinc alloy buckles for formal and casual wear. Manufactured for export and private labels.",
        verified_description_urdu="اعلیٰ کوالٹی اصلی چمڑے کی باضابطہ اور کیژول بیلٹس، مضبوط بکلز اور پائیدار فنشنگ کے ساتھ برآمدی معیار پر تیار کی جاتی ہیں۔",
        images=[
            CatalogueImage(
                image_id="leather_belt_classic",
                title="Classic Formal Leather Belt",
                description="Top-grain black leather belt with brushed silver buckle.",
                relative_path="/catalogue/leather_belts/classic_black.jpg",
                is_available=False,
                provenance="placeholder",
            ),
            CatalogueImage(
                image_id="leather_belt_brown",
                title="Executive Brown Leather Belt",
                description="Burnished edge brown leather belt with matte gunmetal buckle.",
                relative_path="/catalogue/leather_belts/executive_brown.jpg",
                is_available=False,
                provenance="placeholder",
            ),
            CatalogueImage(
                image_id="leather_belt_formal_set_01",
                title="Formal Belts – Black, Brown & Tan (Reference)",
                description="Three formal belts coiled together — black, dark brown, and tan/cognac — each with a single-prong silver pin buckle and stitched edges. Visual reference only; material (leather vs. PU) unconfirmed from image.",
                relative_path="/catalogue/leather_belts/belt_leather_formal_set_black_brown_tan_01.png",
                is_available=True,
                aliases=[
                    "leather belt set", "formal belt black", "formal belt brown", "formal belt tan",
                    "black leather belt", "brown leather belt", "men leather belt", "pin buckle belt",
                    "چمڑے کی بیلٹ سیٹ", "فارمل بیلٹ", "لیدر بیلٹ کلیکشن"
                ],
                provenance="internet_reference",
            ),
            CatalogueImage(
                image_id="leather_belt_tan_brown_pair_01",
                title="Formal Belts – Tan & Dark Brown Pair (Client Sample)",
                description="Two upright formal belts: tan/camel with brass antique buckle and double-stitched keeper, dark brown with antique silver buckle. Visual appearance consistent with leather; material grade (full-grain / top-grain / PU) unconfirmed from image.",
                relative_path="/catalogue/leather_belts/belt_leather_tan_darkbrown_formal_set_01.jpg",
                is_available=True,
                aliases=[
                    "tan leather belt", "dark brown leather belt", "brass buckle belt",
                    "antique buckle belt", "formal pair", "men formal belt",
                    "ٹین لیدر بیلٹ", "براؤن لیدر بیلٹ", "پیتل بکل"
                ],
                provenance="client_provided",
            ),
        ]
    ),

    # -----------------------------------------------------------------------
    # 2. REVERSIBLE LEATHER BELTS
    # -----------------------------------------------------------------------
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
                is_available=True,
                provenance="placeholder",
            )
        ]
    ),

    # -----------------------------------------------------------------------
    # 3. FASHION PU & GIRLS' BELTS
    # -----------------------------------------------------------------------
    Product(
        product_id="fashion_pu_belts",
        product_name="Fashion PU & Girls' Belts",
        product_name_urdu="فیشن پی یو اور گرلز بیلٹس",
        category="Belts",
        keywords=[
            "pu belt", "pu belts", "fashion belt", "fashion belts", "girls belt", "girls belts",
            "ladies belt", "ladies belts", "skinny belt", "synthetic leather", "suede belt",
            "women belt", "women belts",
            "پی یو بیلٹ", "لیڈیز بیلٹ", "گرلز بیلٹ", "فیشن بیلٹ",
        ],
        verified_description="High-grade synthetic polyurethane (PU) fashion belts in various widths, textures, and contemporary buckle finishes for women's and girls' apparel.",
        verified_description_urdu="جدید فیشن، مختلف چوڑائیوں اور پرکشش رنگوں میں خواتین اور بچیوں کے لیے بہترین کوالٹی پی یو بیلٹس۔",
        images=[
            CatalogueImage(
                image_id="fashion_pu_skinny",
                title="Slim Fashion PU Belt",
                description="Textured PU skinny belt with gold-finish buckle.",
                relative_path="/catalogue/fashion_pu/slim_gold.jpg",
                is_available=False,
                provenance="placeholder",
            ),
            CatalogueImage(
                image_id="fashion_pu_ladies_suede_01",
                title="Ladies' Fashion Belts – Suede PU Multicolour Set",
                description="Four slim ladies' belts coiled side by side in tan, beige, pink, and grey with matte suede-like PU finish and double-prong square pin buckles.",
                relative_path="/catalogue/fashion_pu/belt_pu_fashion_ladies_suede_multicolor_01.png",
                is_available=True,
                aliases=[
                    "ladies belt", "women belt", "suede belt", "fashion belt set",
                    "pink belt", "grey belt", "slim belt", "double prong buckle",
                    "خواتین بیلٹ", "سوڈ بیلٹ", "پنک بیلٹ", "گرلز بیلٹ سیٹ"
                ],
                provenance="internet_reference",
            ),
            CatalogueImage(
                image_id="fashion_pu_tan_brass_01",
                title="Tan Fashion Belt – Brass Buckle",
                description="Single wide tan/cognac fashion belt with oval brass/gold single-prong buckle and punched holes. Smooth matte finish; material (genuine leather vs. PU) unconfirmed from image.",
                relative_path="/catalogue/fashion_pu/belt_pu_fashion_tan_brass_buckle_01.jpg",
                is_available=True,
                aliases=[
                    "tan belt", "cognac belt", "brass buckle belt", "gold buckle belt",
                    "fashion belt", "ladies casual belt", "wide belt",
                    "ٹین بیلٹ", "سونے کے بکل والی بیلٹ"
                ],
                provenance="client_provided",
            ),
        ]
    ),

    # -----------------------------------------------------------------------
    # 4. SILICONE-DIPPED DRAWCORDS
    # -----------------------------------------------------------------------
    Product(
        product_id="silicone_drawcords",
        product_name="Silicone-Dipped Drawcords",
        product_name_urdu="سلیکون ڈِپ ڈرا کورڈز",
        category="Drawcords & Trims",
        keywords=[
            "silicone drawcord", "silicone drawcords", "silicone dipped", "rubber tip cord",
            "hoodie string", "hoodie strings", "sweatpant cord", "silicone",
            "drawcord", "drawcords", "draw card", "draw cards", "draw cord", "draw cords",
            "tipping", "drawcard", "drawcards", "round drawcord", "round cord",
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
                is_available=True,
                provenance="placeholder",
            ),
            CatalogueImage(
                image_id="silicone_drawcord_round_white_01",
                title="White Round Braided Drawcord – Silicone-Dipped Tips",
                description="Coiled white round braided drawcord on black background with herringbone braid pattern and white dipped/coated tips on both ends. Tip material (silicone vs. plastic) unconfirmed from image.",
                relative_path="/catalogue/silicone_drawcords/drawcord_round_white_silicone_tips_01.png",
                is_available=True,
                aliases=[
                    "round drawcord white", "white hoodie cord", "silicone tip cord",
                    "dipped cord", "white drawcord", "herringbone cord", "hoodie string white",
                    "سفید ڈوری", "سلیکون ٹپ", "گول ڈوری"
                ],
                provenance="internet_reference",
            ),
        ]
    ),

    # -----------------------------------------------------------------------
    # 5. METAL-TIP DRAWCORDS & AGLETS
    # -----------------------------------------------------------------------
    Product(
        product_id="metal_tip_drawcords",
        product_name="Metal-Tip Drawcords & Aglets",
        product_name_urdu="میٹل ٹپ ڈرا کورڈز اور ایگلٹس",
        category="Drawcords & Trims",
        keywords=[
            "metal tip", "metal tips", "metal aglet", "metal aglets", "metal drawcord", "metal drawcords",
            "brass tip cord", "branded aglets", "metal", "metal tipping", "metal draw card",
            "drawcord metal", "aglet", "aglets", "gunmetal aglet", "chrome aglet",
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
                is_available=True,
                provenance="placeholder",
            ),
            CatalogueImage(
                image_id="metal_tip_composite_01",
                title="Assorted Drawcords – Metal & Plastic Tips Composite",
                description="Four drawcords in one image: white round with plastic tips, navy/white round with navy metal aglets, black round with black metal aglets, grey flat with silver metal aglets.",
                relative_path="/catalogue/metal_tip_drawcords/drawcord_assorted_metal_plastic_tips_01.jpg",
                is_available=True,
                aliases=[
                    "assorted drawcord", "metal tip drawcord", "plastic tip drawcord",
                    "round cord metal", "flat cord metal", "navy drawcord", "black drawcord",
                    "ڈرا کارڈ کلیکشن", "میٹل ایگلٹ ڈوری"
                ],
                provenance="client_provided",
            ),
            CatalogueImage(
                image_id="metal_tip_multicolor_01",
                title="Assorted Round & Flat Drawcords – Metal Aglets, 10 Colours",
                description="Grid of 10 drawcords in navy, white, black, grey marl, cream, speckled, tricolour, red, and flat variants, each with colour-matched or contrasting metal aglet tips.",
                relative_path="/catalogue/metal_tip_drawcords/drawcord_assorted_multicolor_metal_aglets_01.jpg",
                is_available=True,
                aliases=[
                    "multicolor drawcord", "10 color drawcord", "round cord set", "flat cord set",
                    "metal aglet set", "drawcord collection", "coloured cords",
                    "رنگین ڈوری سیٹ", "میٹل ٹپ کلیکشن"
                ],
                provenance="client_provided",
            ),
            CatalogueImage(
                image_id="metal_tip_reflective_01",
                title="Reflective Round Drawcords – Metal Aglets, Burgundy / Navy / Orange",
                description="Three pairs of round braided drawcords with reflective thread: burgundy with silver aglets, navy with black aglets, orange with gunmetal aglets.",
                relative_path="/catalogue/metal_tip_drawcords/drawcord_round_reflective_metal_aglets_assorted_01.jpg",
                is_available=True,
                aliases=[
                    "reflective drawcord", "reflective cord", "burgundy drawcord", "navy drawcord",
                    "orange drawcord", "reflective hoodie string", "hi-vis cord",
                    "ریفلیکٹو ڈوری", "چمکدار ڈوری"
                ],
                provenance="client_provided",
            ),
        ]
    ),

    # -----------------------------------------------------------------------
    # 6. PLASTIC-TIP DRAWCORDS
    # -----------------------------------------------------------------------
    Product(
        product_id="plastic_tip_drawcords",
        product_name="Plastic-Tip Drawcords",
        product_name_urdu="پلاسٹک ٹپ ڈرا کورڈز",
        category="Drawcords & Trims",
        keywords=[
            "plastic tip", "plastic tips", "heat shrink cord", "clear aglet", "clear aglets",
            "standard drawcord", "plastic drawcord", "plastic drawcords", "plastic", "plastic tipping",
            "flat drawcord", "flat cord", "woven drawcord",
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
                is_available=True,
                provenance="placeholder",
            ),
            CatalogueImage(
                image_id="plastic_tip_flat_yellow_01",
                title="Yellow Flat Drawcord – Clear Plastic Tips",
                description="Coiled yellow/mustard flat woven drawcord with wide lace-like profile and clear/yellow heat-sealed plastic aglets on both ends.",
                relative_path="/catalogue/plastic_tip_drawcords/drawcord_flat_yellow_plastic_tips_01.png",
                is_available=True,
                aliases=[
                    "flat drawcord yellow", "yellow cord", "mustard drawcord", "flat woven cord",
                    "heat sealed cord", "clear aglet flat", "lace cord",
                    "پیلی ڈوری", "فلیٹ ڈوری", "پلاسٹک ٹپ فلیٹ"
                ],
                provenance="internet_reference",
            ),
        ]
    ),

    # -----------------------------------------------------------------------
    # 7. CUSTOM WEBBING BELTS & INDUSTRIAL TAPE
    # -----------------------------------------------------------------------
    Product(
        product_id="webbing_belts",
        product_name="Custom Webbing Belts & Industrial Tape",
        product_name_urdu="ویبنگ بیلٹس اور انڈسٹریل ٹیپ",
        category="Webbing",
        keywords=[
            "webbing belt", "webbing belts", "canvas belt", "canvas belts", "tactical belt", "tactical belts",
            "military belt", "military belts", "nylon tape", "polyester webbing", "webbing",
            "d-ring belt", "d ring belt", "automatic buckle belt", "stripe belt", "striped belt",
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
                is_available=False,
                provenance="placeholder",
            ),
            CatalogueImage(
                image_id="webbing_belt_navy_auto_01",
                title="Navy Canvas/Webbing Belt – Automatic Buckle",
                description="Coiled navy blue webbing belt with smooth silver metal automatic/no-prong slider buckle. Military/tactical plain navy nylon or polyester style.",
                relative_path="/catalogue/webbing_belts/belt_webbing_navy_automatic_buckle_01.png",
                is_available=True,
                aliases=[
                    "canvas belt navy", "automatic buckle belt", "slider buckle belt",
                    "military belt navy", "tactical nylon belt", "no prong belt",
                    "نیوی ویبنگ بیلٹ", "آٹومیٹک بکل بیلٹ"
                ],
                provenance="internet_reference",
            ),
            CatalogueImage(
                image_id="webbing_belt_navy_red_stripe_01",
                title="Navy/Red/White Striped Webbing Belt – Double D-Ring",
                description="Blue/navy webbing belt with red and white centre stripes in tricolour pattern, double D-ring silver closure. Classic preppy/nautical nylon webbing style.",
                relative_path="/catalogue/webbing_belts/belt_webbing_navy_red_white_stripe_d_ring_01.jpg",
                is_available=True,
                aliases=[
                    "striped webbing belt", "navy red white belt", "d-ring belt stripe",
                    "nautical belt", "preppy belt", "canvas stripe belt",
                    "دھاری دار ویبنگ بیلٹ", "ڈی رِنگ بیلٹ"
                ],
                provenance="client_provided",
            ),
            CatalogueImage(
                image_id="webbing_belt_elastic_stripe_01",
                title="Navy/Red/White Elastic Stripe Belt – D-Ring",
                description="Blue and red-white striped elastic woven belt with PU leather navy tabs and single D-ring closure. Fashion/ladies casual style.",
                relative_path="/catalogue/webbing_belts/belt_webbing_elastic_navy_red_white_d_ring_01.jpg",
                is_available=True,
                aliases=[
                    "elastic stripe belt", "elastic webbing belt", "ladies stripe belt",
                    "d-ring elastic belt", "stretch belt navy",
                    "الاسٹک دھاری بیلٹ", "خواتین ویبنگ بیلٹ"
                ],
                provenance="client_provided",
            ),
            CatalogueImage(
                image_id="webbing_belt_navy_blue_stripe_01",
                title="Navy/Blue Stripe Webbing Belt – D-Ring",
                description="Navy/royal blue webbing belt with bright blue centre stripe, double D-ring gunmetal closure, and navy PU leather tip/keeper.",
                relative_path="/catalogue/webbing_belts/belt_webbing_navy_blue_stripe_d_ring_01.jpg",
                is_available=True,
                aliases=[
                    "navy blue webbing belt", "blue stripe d-ring", "canvas navy belt",
                    "نیوی بلیو دھاری بیلٹ"
                ],
                provenance="client_provided",
            ),
            CatalogueImage(
                image_id="webbing_belt_tricolor_stripe_01",
                title="Navy/Light Blue/White Striped Canvas Belt",
                description="Multicolour striped canvas/webbing belt in navy, light blue and white with single-prong silver buckle and navy suede/PU leather tip. Rolled with visible punch holes.",
                relative_path="/catalogue/webbing_belts/belt_webbing_navy_lightblue_white_stripe_01.jpg",
                is_available=True,
                aliases=[
                    "canvas stripe belt", "three colour belt", "navy light blue belt",
                    "canvas men belt", "stripe pin buckle belt",
                    "تین رنگ کینوس بیلٹ"
                ],
                provenance="client_provided",
            ),
            CatalogueImage(
                image_id="webbing_belt_grommet_01",
                title="Navy/White Stripe Woven Belt – Brass Grommets & Buckle",
                description="Navy blue knitted/woven stretch belt with white centre stripe, brass rectangular pin buckle, brass grommets/eyelets along the white stripe, and tan leather tip and keeper.",
                relative_path="/catalogue/webbing_belts/belt_webbing_navy_white_stripe_grommet_brass_01.jpg",
                is_available=True,
                aliases=[
                    "grommet belt", "eyelet belt", "woven grommet belt",
                    "brass grommet belt", "navy white grommet", "tan leather tip webbing",
                    "گرومٹ بیلٹ", "پیتل بیلٹ"
                ],
                provenance="client_provided",
            ),
            CatalogueImage(
                image_id="webbing_belt_kids_cartoon_01",
                title="Kids' Printed Canvas Belt – Cartoon Shark / Yellow",
                description="Yellow/cream woven canvas belt with cartoon shark/fish and 'Smile' print in blue and red, D-ring black metal closure and tan PU leather tips. Children's novelty style.",
                relative_path="/catalogue/webbing_belts/belt_webbing_kids_cartoon_shark_print_yellow_01.jpg",
                is_available=True,
                aliases=[
                    "kids belt", "children belt", "kids canvas belt", "cartoon belt",
                    "novelty belt", "printed belt kids", "shark belt",
                    "بچوں کی بیلٹ", "پرنٹڈ بیلٹ"
                ],
                provenance="client_provided",
            ),
            CatalogueImage(
                image_id="webbing_belt_grommet_02",
                title="Navy/White Stripe Woven Belt – Brass Grommets & Buckle (Variant)",
                description="Similar to webbing_belt_grommet_01 — navy knitted/woven stretch belt with white stripe, brass pin buckle, brass grommets and tan leather tip. Possible colour or size variant.",
                relative_path="/catalogue/webbing_belts/belt_webbing_navy_white_stripe_grommet_brass_02.jpg",
                is_available=True,
                aliases=[
                    "grommet belt variant", "navy grommet belt 2", "brass grommet webbing",
                    "گرومٹ بیلٹ ویریئنٹ"
                ],
                provenance="client_provided",
            ),
        ]
    ),

    # -----------------------------------------------------------------------
    # 8. BRAIDED & WOVEN BELTS
    # -----------------------------------------------------------------------
    Product(
        product_id="braided_belts",
        product_name="Braided & Woven Belts",
        product_name_urdu="بریڈڈ اور بُنی ہوئی بیلٹس",
        category="Belts",
        keywords=[
            "braided belt", "braided belts", "woven belt", "woven belts", "braid belt",
            "stretch belt", "elastic belt", "rope belt", "herringbone belt",
            "d-ring woven", "canvas woven belt", "striped braid belt",
            "بریڈڈ بیلٹ", "بُنی ہوئی بیلٹ", "الاسٹک بیلٹ", "رسی بیلٹ",
            "बुनी हुई बेल्ट", "ब्रेडेड बेल्ट"
        ],
        verified_description="Woven, braided, and stretch belts in herringbone, rope-braid, and stripe patterns with leather or PU tips, pin buckles, and D-ring closures.",
        verified_description_urdu="بُنی ہوئی اور بریڈڈ بیلٹس مختلف ڈیزائنوں اور رنگوں میں، لیدر ٹپس اور پن بکلز کے ساتھ دستیاب۔",
        images=[
            CatalogueImage(
                image_id="belt_braided_navy_herringbone_01",
                title="Navy Braided Belt – Brown Leather Tip, Silver Buckle",
                description="Dark navy/charcoal braided belt with herringbone braid pattern, silver rectangular pin buckle, and brown leather tip and keeper. Coiled on white background.",
                relative_path="/catalogue/belts/braided/belt_braided_navy_herringbone_brown_tip_01.png",
                is_available=True,
                aliases=[
                    "herringbone belt navy", "navy braid belt", "braided casual belt",
                    "silver buckle braided", "men braided belt",
                    "نیوی بریڈڈ بیلٹ", "ہیرنگبون بیلٹ"
                ],
                provenance="internet_reference",
            ),
            CatalogueImage(
                image_id="belt_braided_tan_rope_01",
                title="Tan Rope-Braided Belt – Silver Buckle",
                description="Tan/camel coloured thick rope-braid construction belt with silver/brushed rectangular pin buckle and tan leather keeper. Coiled on white background.",
                relative_path="/catalogue/belts/braided/belt_braided_tan_rope_braid_silver_buckle_01.png",
                is_available=True,
                aliases=[
                    "rope braid belt", "tan braided belt", "rope belt tan",
                    "camel braid belt", "thick braid belt",
                    "ٹین رسی بیلٹ", "رسی بریڈڈ بیلٹ"
                ],
                provenance="internet_reference",
            ),
            CatalogueImage(
                image_id="belt_braided_stretch_multicolor_01",
                title="Braided Stretch Belts – Assorted Multicolour Set",
                description="Six braided/woven elastic stretch belts in a 2×3 grid: striped blue-black-cream, plain off-white, olive/khaki, multi-stripe light blue-green-white, chevron weave, and black-red-white striped. All with leather-look tips.",
                relative_path="/catalogue/belts/braided/belt_braided_stretch_assorted_multicolor_01.jpg",
                is_available=True,
                aliases=[
                    "stretch braided belt", "elastic woven belt", "striped braided belt",
                    "braided belt set", "multicolor braided", "men casual braided",
                    "الاسٹک بریڈڈ بیلٹ", "رنگین بریڈڈ بیلٹ"
                ],
                provenance="client_provided",
            ),
            CatalogueImage(
                image_id="belt_braided_cream_stripe_d_ring_01",
                title="Cream Woven Belt – Navy/Orange Stripe, D-Ring",
                description="Cream/beige woven belt with navy and orange diagonal stripe pattern, D-ring silver metal closure and brown leather tip. Flat woven canvas/cotton construction.",
                relative_path="/catalogue/belts/braided/belt_braided_cream_navy_orange_stripe_d_ring_01.jpg",
                is_available=True,
                aliases=[
                    "d-ring woven belt", "cream woven belt", "striped woven belt",
                    "canvas woven belt", "navy orange stripe belt",
                    "کریم بُنی بیلٹ", "دھاری دار بُنی بیلٹ"
                ],
                provenance="client_provided",
            ),
            CatalogueImage(
                image_id="belt_braided_navy_herringbone_gold_01",
                title="Navy Herringbone Woven Belt – Gold D-Ring",
                description="Navy blue flat herringbone-woven belt with white fleck detail and brass/gold D-ring closure. Close-up showing weave texture and ring hardware.",
                relative_path="/catalogue/belts/braided/belt_braided_navy_herringbone_gold_d_ring_01.jpg",
                is_available=True,
                aliases=[
                    "herringbone woven belt", "navy gold d-ring", "flat woven d-ring belt",
                    "macrame belt", "navy herringbone gold",
                    "نیوی ہیرنگبون سونا ڈی رِنگ"
                ],
                provenance="client_provided",
            ),
        ]
    ),

    # -----------------------------------------------------------------------
    # 9. SUSPENDERS & BRACES
    # -----------------------------------------------------------------------
    Product(
        product_id="suspenders",
        product_name="Suspenders & Braces",
        product_name_urdu="سسپینڈرز اور بریسز",
        category="Suspenders",
        keywords=[
            "suspenders", "braces", "elastic suspenders", "suspender clip", "suspender clips",
            "y-back suspenders", "y back suspenders", "y back braces", "men suspenders",
            "kids suspenders", "children suspenders", "button suspenders",
            "سسپینڈرز", "بریسز", "بچوں کے سسپینڈرز",
            "सस्पेंडर", "ब्रेसेज़"
        ],
        verified_description="Elastic and woven suspenders/braces in Y-back and clip styles for men, women, and children. Available with metal clips, button loops, and custom leather back patches.",
        verified_description_urdu="مردوں، خواتین اور بچوں کے لیے الاسٹک اور بُنے ہوئے سسپینڈرز اور بریسز، میٹل کلپس اور مختلف اسٹائل میں دستیاب۔",
        images=[
            CatalogueImage(
                image_id="suspenders_clip_black_01",
                title="Black Elastic Suspenders – Chrome Clip Detail",
                description="Close-up of two black elastic suspender straps with large shiny chrome metal pinch-clips/bulldog clips. Classic heavy-duty suspender clip hardware.",
                relative_path="/catalogue/suspenders/clip/suspenders_clip_black_elastic_chrome_01.png",
                is_available=True,
                aliases=[
                    "black suspenders", "elastic suspenders black", "clip suspenders",
                    "chrome clip braces", "bulldog clip suspenders", "metal clip braces",
                    "کالے سسپینڈرز", "کلپ سسپینڈرز"
                ],
                provenance="internet_reference",
            ),
            CatalogueImage(
                image_id="suspenders_clip_red_01",
                title="Red Elastic Suspenders – Silver Clip Detail",
                description="Red wide elastic suspender strap with silver metal bulldog/alligator-style clips. Product view on white background showing clip mechanism detail.",
                relative_path="/catalogue/suspenders/clip/suspenders_clip_red_elastic_silver_01.png",
                is_available=True,
                aliases=[
                    "red suspenders", "red elastic braces", "alligator clip suspenders",
                    "silver clip suspenders", "clip detail suspenders",
                    "لال سسپینڈرز"
                ],
                provenance="internet_reference",
            ),
            CatalogueImage(
                image_id="suspenders_y_back_black_01",
                title="Black Checkered Y-Back Suspenders with Clip",
                description="Full Y-back suspenders in black with checkered/woven pattern, three metal pinch clips at bottom, leather back patch at Y-junction, silver adjustment hardware.",
                relative_path="/catalogue/suspenders/y_back/suspenders_y_back_black_checkered_clip_01.png",
                is_available=True,
                aliases=[
                    "y-back suspenders black", "y back braces", "checkered suspenders",
                    "men y-back braces", "formal suspenders", "clip y-back",
                    "وائے بیک سسپینڈرز", "چیکڈ بریسز"
                ],
                provenance="internet_reference",
            ),
            CatalogueImage(
                image_id="suspenders_y_back_red_01",
                title="Red Slim Y-Back Suspenders with Clip",
                description="Full Y-back suspenders in red elastic with three silver metal clips, red leather/PU Y-junction patch, slim straps. Unisex slim suspender style.",
                relative_path="/catalogue/suspenders/y_back/suspenders_y_back_red_elastic_slim_clip_01.png",
                is_available=True,
                aliases=[
                    "red y-back suspenders", "slim suspenders red", "women suspenders",
                    "unisex slim braces", "y-back clip red",
                    "لال سلم سسپینڈرز"
                ],
                provenance="internet_reference",
            ),
            CatalogueImage(
                image_id="suspenders_kids_navy_01",
                title="Kids' Y-Back Suspenders – Navy Stripe with Star Patch",
                description="Children's Y-back suspenders in navy blue and white stripes with a star-shaped tan leather/PU back patch. PU leather tabs at ends (button-loop style attachment). Slim straps in children's sizing.",
                relative_path="/catalogue/suspenders/kids/suspenders_kids_navy_stripe_star_patch_01.jpg",
                is_available=True,
                aliases=[
                    "kids suspenders", "children suspenders", "boys suspenders",
                    "girls suspenders", "navy stripe suspenders kids", "star patch braces",
                    "button suspenders kids",
                    "بچوں کے سسپینڈرز", "نیوی بچے سسپینڈرز", "ستارہ پیچ"
                ],
                provenance="client_provided",
            ),
        ]
    ),

    # -----------------------------------------------------------------------
    # 10. RIBBONS & TAPES
    # -----------------------------------------------------------------------
    Product(
        product_id="ribbons",
        product_name="Ribbons & Tapes",
        product_name_urdu="ربنز اور ٹیپس",
        category="Ribbons & Trims",
        keywords=[
            "ribbon", "ribbons", "satin ribbon", "grosgrain ribbon", "elastic ribbon",
            "woven tape", "elastic tape", "fabric tape", "decorative ribbon",
            "ربن", "ٹیپ", "ساٹن ربن",
            "रिबन", "टेप", "साटन रिबन"
        ],
        verified_description="Woven, satin, and elastic ribbon tapes in a wide variety of widths and colours for garment trimming, packaging, and decorative applications.",
        verified_description_urdu="گارمنٹ ٹرمنگ اور سجاوٹ کے لیے ساٹن، گراسگرین اور الاسٹک ربنز مختلف رنگوں اور چوڑائیوں میں۔",
        images=[
            CatalogueImage(
                image_id="ribbon_elastic_white_roll_01",
                title="White Woven Elastic Ribbon Roll",
                description="Large roll of wide flat white woven elastic/ribbon tape on a cardboard core. Plain white, smooth finish — grosgrain or woven elastic webbing material.",
                relative_path="/catalogue/ribbons/ribbon_elastic_tape_white_roll_01.png",
                is_available=True,
                aliases=[
                    "white ribbon roll", "elastic ribbon", "woven elastic tape",
                    "grosgrain ribbon white", "suspender elastic",
                    "سفید ربن رول", "الاسٹک ٹیپ"
                ],
                provenance="internet_reference",
            ),
            CatalogueImage(
                image_id="ribbon_satin_multicolor_01",
                title="Multicolour Satin Ribbon Rolls – Assorted",
                description="Multiple rolls of shiny satin ribbon in a wide variety of colours including pink, white, lavender, grey, rose gold, teal, yellow, brown, gold, magenta, green, red, navy, black, and blue. Glossy wide satin finish.",
                relative_path="/catalogue/ribbons/ribbon_satin_multicolor_assorted_rolls_01.png",
                is_available=True,
                aliases=[
                    "satin ribbon", "glossy ribbon", "multicolor ribbon set",
                    "satin ribbon rolls", "decorative ribbon", "fashion ribbon",
                    "ساٹن ربن", "چمکدار ربن", "رنگین ربن"
                ],
                provenance="internet_reference",
            ),
        ]
    ),

    # -----------------------------------------------------------------------
    # 11. YARN
    # -----------------------------------------------------------------------
    Product(
        product_id="yarn",
        product_name="Yarn",
        product_name_urdu="دھاگہ / یارن",
        category="Yarn & Thread",
        keywords=[
            "yarn", "yarn cone", "textile yarn", "cotton yarn", "industrial yarn",
            "دھاگہ", "یارن", "سوت", "کپاس کا دھاگہ",
            "धागा", "यार्न", "सूत"
        ],
        verified_description="Industrial cone-wound yarn in various fibre compositions for garment and accessory manufacturing.",
        verified_description_urdu="گارمنٹ اور ٹرمنگ مینوفیکچرنگ کے لیے صنعتی کونوں میں لپٹا ہوا یارن۔",
        images=[
            CatalogueImage(
                image_id="yarn_cones_white_01",
                title="White Yarn Cones – Industrial Batch",
                description="Rows of large white cone-shaped spools tightly packed together, all white yarn wound on cardboard cones with grey plastic cores. Industrial factory setting.",
                relative_path="/catalogue/yarn/yarn_cones_white_industrial_01.png",
                is_available=True,
                aliases=[
                    "yarn cone", "white yarn", "industrial yarn", "cotton yarn cones",
                    "textile yarn spool", "yarn stock",
                    "یارن کون", "سفید یارن", "دھاگہ کون"
                ],
                provenance="internet_reference",
            ),
        ]
    ),

    # -----------------------------------------------------------------------
    # 12. SEWING THREAD
    # -----------------------------------------------------------------------
    Product(
        product_id="sewing_thread",
        product_name="Sewing Thread",
        product_name_urdu="سلائی کا دھاگہ",
        category="Yarn & Thread",
        keywords=[
            "sewing thread", "thread", "thread cone", "overlocking thread", "serger thread",
            "polyester thread", "multicolor thread",
            "سلائی دھاگہ", "دھاگہ", "تھریڈ",
            "सिलाई धागा", "धागा", "थ्रेड"
        ],
        verified_description="Industrial polyester sewing and overlocking thread cones in a wide range of colours for garment manufacturing.",
        verified_description_urdu="گارمنٹ سلائی کے لیے پولیسٹر سلائی اور اوورلاکنگ تھریڈ کونز، متعدد رنگوں میں۔",
        images=[
            CatalogueImage(
                image_id="sewing_thread_cones_multicolor_01",
                title="Multicolour Sewing Thread Cones – Assorted Set",
                description="15 colourful sewing/overlocking thread cones on white surface. Colours include navy, teal, red, purple, magenta, lime, pink, grey, blue, terracotta. Yellow plastic cores. Classic thread cone shape.",
                relative_path="/catalogue/sewing_thread/sewing_thread_cones_multicolor_assorted_01.png",
                is_available=True,
                aliases=[
                    "sewing thread cones", "thread set multicolor", "overlocking thread",
                    "serger thread cones", "polyester thread assorted",
                    "سلائی دھاگہ کون", "رنگین تھریڈ", "اوورلاکنگ تھریڈ"
                ],
                provenance="internet_reference",
            ),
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

    def get_products_by_category(self, category: str) -> List[Product]:
        if not category:
            return []
        cat_lower = category.strip().lower()
        return [p for p in self._products_list if p.category.strip().lower() == cat_lower]

    def get_next_category_image(
        self,
        current_product_id: Optional[str],
        shown_image_ids: List[str],
        scope: str = "category",
    ) -> Optional[Tuple[Product, CatalogueImage, bool]]:
        """Finds the next unseen image within the current product, and if `scope == 'category'`,
        continues seamlessly across all other products sharing the same category.
        """
        current_prod = self.get_product(current_product_id) if current_product_id else None
        if not current_prod:
            return None

        # 1. Try unseen images in the current product first
        unseen_in_prod = current_prod.get_unseen_image(shown_image_ids, allow_fallback_cycle=False)
        if unseen_in_prod is not None:
            return (current_prod, unseen_in_prod, False)

        # 2. If scope is 'category', search sibling products in the same category
        same_cat_products = (
            self.get_products_by_category(current_prod.category)
            if scope == "category"
            else [current_prod]
        )
        if not same_cat_products:
            same_cat_products = [current_prod]

        try:
            start_idx = [p.product_id for p in same_cat_products].index(current_prod.product_id)
            ordered_prods = same_cat_products[start_idx + 1:] + same_cat_products[:start_idx + 1]
        except ValueError:
            ordered_prods = same_cat_products

        for prod in ordered_prods:
            unseen_img = prod.get_unseen_image(shown_image_ids, allow_fallback_cycle=False)
            if unseen_img is not None:
                return (prod, unseen_img, False)

        # 3. All images in the scope have been shown -> rotate cleanly to oldest shown image
        candidates: List[Tuple[Product, CatalogueImage]] = []
        for prod in ordered_prods:
            for img in prod.get_available_images():
                candidates.append((prod, img))

        if not candidates:
            return None

        def _last_seen_pos(pair: Tuple[Product, CatalogueImage]) -> int:
            target_id = pair[1].image_id
            for idx in range(len(shown_image_ids) - 1, -1, -1):
                if shown_image_ids[idx] == target_id:
                    return idx
            return -1

        best_prod, best_img = min(candidates, key=_last_seen_pos)
        return (best_prod, best_img, True)

    def count_unseen_in_scope(
        self, product_id: str, shown_image_ids: List[str]
    ) -> Tuple[int, int]:
        """Returns `(unseen_in_product, unseen_in_category)`."""
        prod = self.get_product(product_id)
        if not prod:
            return (0, 0)
        seen = set(shown_image_ids)
        unseen_prod = sum(1 for img in prod.get_available_images() if img.image_id not in seen)
        unseen_cat = sum(
            1
            for p in self.get_products_by_category(prod.category)
            for img in p.get_available_images()
            if img.image_id not in seen
        )
        return (unseen_prod, unseen_cat)

    def validate_ids(self, product_id: Optional[str], image_id: Optional[str] = None) -> bool:
        if not product_id or product_id not in self._products_by_id:
            return False
        if image_id is None:
            return True
        prod = self._products_by_id[product_id]
        return any(img.image_id == image_id for img in prod.images)

    def find_by_query(self, query: str) -> Optional[Product]:
        """Matches against product names, keywords, and image aliases using word boundaries."""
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

            for img in prod.images:
                for alias in img.aliases:
                    alias_lower = alias.lower()
                    if _contains_term(q, alias_lower):
                        score = len(alias_lower)
                        if score > best_len:
                            best_match, best_len = prod, score

        return best_match

    def export_summary_for_agent(self) -> str:
        """Compact summary of products, approved IDs, image aliases and descriptions."""
        lines = []
        for p in self._products_list:
            available_imgs = p.get_available_images()
            img_ids = [img.image_id for img in available_imgs] or ["(no approved images currently)"]
            lines.append(
                f"- Product ID: {p.product_id} | Name: {p.product_name} ({p.product_name_urdu})"
            )
            lines.append(f"  Category: {p.category} | Approved Image IDs: {', '.join(img_ids)}")
            lines.append(f"  Description: {p.verified_description}")
            all_aliases: List[str] = []
            for img in available_imgs:
                all_aliases.extend(img.aliases)
            if all_aliases:
                lines.append(f"  Image aliases: {', '.join(dict.fromkeys(all_aliases))}")
        return "\n".join(lines)


catalogue = CatalogueRegistry()