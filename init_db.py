import sqlite3
import os
import json
from datetime import datetime
from werkzeug.security import generate_password_hash

DB_PATH = os.path.join(os.path.dirname(__file__), 'slg_store.db')

# Full 54-item catalog sourced from all 4 official catalog sheets
# Prices are intentionally kept at 0.0 (Price on Request - Customer communicates with us for best pricing)
CATALOG_PRODUCTS = [
    # ==================== SHEET 1: SQUARE & RECTANGLE PLATES (8) ====================
    ('SI110 - 10" Square Plate', 'SI110 - 10 అంగుళాల చతురస్ర ప్లేట్', 'square_plates',
     'Premium full-course square areca palm leaf plate (10"). Ideal for weddings, buffets, catering & grand functions. Contact us for best custom pricing.',
     'వివాహాలు, బఫే మరియు పెద్ద వేడుకల కోసం ప్రీమియం 10" చతురస్ర ప్లేట్. ఉత్తమ ధరల కోసం మమ్మల్ని సంప్రదించండి.',
     '10 Inch (SI110)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si110_10_square.jpg', 'SI110 • Buffet Special', 4.9, 118, 1),

    ('SI109 - 9" Square Plate', 'SI109 - 9 అంగుళాల చతురస్ర ప్లేట్', 'square_plates',
     'Spacious 9" natural square plate with raised spill-safe edges. Great for meals, combo servings and eco-friendly events.',
     'భోజనం మరియు వేడుకలకు అనువైన 9" చతురస్ర సహజ ఆకు ప్లేట్.',
     '9 Inch (SI109)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si109_9_square.jpg', 'SI109 • Square', 4.9, 86, 0),

    ('SI108 - 8" Square Plate', 'SI108 - 8 అంగుళాల చతురస్ర ప్లేట్', 'square_plates',
     'Designer 8" medium square plate. Rigid, heat-resistant and chemical-free for parties and daily eco dining.',
     'పార్టీలు మరియు రోజువారీ ఉపయోగం కోసం ఆకర్షణీయమైన 8" చతురస్ర ప్లేట్.',
     '8 Inch (SI108)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si108_8_square.jpg', 'SI108 • Top Rated', 4.9, 94, 1),

    ('SI107 - 7" Square Plate', 'SI107 - 7 అంగుళాల చతురస్ర ప్లేట్', 'square_plates',
     'Versatile 7" square plate suitable for snacks, tiffins, chaat, breakfast and light meals.',
     'టిఫిన్, స్నాక్స్ మరియు తేలికపాటి భోజనానికి అనువైన 7" చతురస్ర ప్లేట్.',
     '7 Inch (SI107)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si107_7_square.jpg', 'SI107 • Square', 4.8, 62, 0),

    ('SI106 - 6" Square Plate', 'SI106 - 6 అంగుళాల చతురస్ర ప్లేట్', 'square_plates',
     'Modern 6" square appetizer plate. Excellent for pastries, samosas, starters and breakfast servings.',
     'సమోసాలు, స్టార్టర్స్ మరియు అల్పాహారం కోసం ఆధునిక 6" చతురస్ర ప్లేట్.',
     '6 Inch (SI106)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si106_6_square.jpg', 'SI106 • Appetizer', 4.8, 58, 0),

    ('SI105 - 5" Square Plate', 'SI105 - 5 అంగుళాల చతురస్ర ప్లేట్', 'square_plates',
     'Compact 5" square snack plate for sweets, starters, dry fruits and prasadam.',
     'స్వీట్లు, స్టార్టర్స్ మరియు ప్రసాదం కోసం 5" చతురస్ర ప్లేట్.',
     '5 Inch (SI105)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si105_5_square.jpg', 'SI105 • Snack', 4.8, 49, 0),

    ('SI104 - 4" Square Plate', 'SI104 - 4 అంగుళాల చతురస్ర ప్లేట్', 'square_plates',
     'Miniature 4" square plate ideal for desserts, sweets, tasting portions and dry fruits.',
     'స్వీట్లు, డ్రై ఫ్రూట్స్ మరియు డెజర్ట్‌ల కోసం చిన్న 4" చతురస్ర ప్లేట్.',
     '4 Inch (SI104)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si104_4_square.jpg', 'SI104 • Sweet Plate', 4.7, 41, 0),

    ('SI178 - 7x8" Rectangle Plate', 'SI178 - 7x8" దీర్ఘచతురస్ర ప్లేట్', 'square_plates',
     'Sturdy 7"×8" rectangular natural plate with smooth finish. Ideal for tiffins, kebabs, snacks and catering presentations.',
     'టిఫిన్, స్నాక్స్ మరియు క్యాటరింగ్ వడ్డింపుల కోసం బలమైన 7x8" దీర్ఘచతురస్ర ప్లేట్.',
     '7x8 Inch (SI178)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si178_7x8_rect.jpg', 'SI178 • Rectangle', 4.9, 73, 0),

    # ==================== SHEET 1: ROUND & LIP PLATES (8) ====================
    ('SI212 - 12" Round Plate', 'SI212 - 12 అంగుళాల గుండ్రని పళ్ళెం', 'round_plates',
     'Grand 12" round feast platter. Generous dining space for traditional thali, festive meals and multi-dish catering.',
     'సాంప్రదాయ విందు భోజనం మరియు శుభకార్యాల కోసం పెద్ద 12" గుండ్రని పళ్ళెం.',
     '12 Inch (SI212)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si212_12_round.jpg', 'SI212 • Grand Platter', 4.9, 102, 1),

    ('SI210 - 10" Round Plate', 'SI210 - 10 అంగుళాల గుండ్రని ప్లేట్', 'round_plates',
     'Classic full meal 10" round dinner plate. Sturdy, leak-proof and hot gravy resistant. Most demanded for weddings & parties.',
     'పూర్తి భోజనం కోసం బలమైన 10" గుండ్రని ప్లేట్. వేడి సాంబార్, కూరలను తట్టుకుంటుంది.',
     '10 Inch (SI210)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si210_10_round.jpg', 'SI210 • Best Seller #1', 5.0, 196, 1),

    ('SI209 - 9" Round Plate', 'SI209 - 9 అంగుళాల గుండ్రని ప్లేట్', 'round_plates',
     'Balanced 9" round meal plate for buffets, office lunches, temple events and family functions.',
     'బఫే, కార్యక్రమాలు మరియు కుటుంబ వేడుకలకు అనువైన 9" గుండ్రని ప్లేట్.',
     '9 Inch (SI209)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si209_9_round.jpg', 'SI209 • Round', 4.9, 88, 0),

    ('SI208 - 8" Round Plate', 'SI208 - 8 అంగుళాల గుండ్రని ప్లేట్', 'round_plates',
     'Versatile 8" medium round plate. Ideal for light meals, chaat, evening snacks and puja distribution.',
     'తేలికపాటి భోజనం, చాట్ మరియు పూజల కోసం 8" గుండ్రని ప్లేట్.',
     '8 Inch (SI208)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si208_8_round.jpg', 'SI208 • Popular', 4.9, 97, 1),

    ('SI207 - 7" Round Plate', 'SI207 - 7 అంగుళాల గుండ్రని ప్లేట్', 'round_plates',
     'Handy 7" round plate perfect for breakfast, snacks, starters, cakes and prasadam.',
     'అల్పాహారం, స్నాక్స్ మరియు ప్రసాదం కోసం 7" గుండ్రని ప్లేట్.',
     '7 Inch (SI207)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si207_7_round.jpg', 'SI207 • Round', 4.8, 66, 0),

    ('SI206 - 6" Round Plate', 'SI206 - 6 అంగుళాల గుండ్రని ప్లేట్', 'round_plates',
     'Compact 6" natural leaf plate for tiffins, sweets, snacks and small gatherings.',
     'టిఫిన్, స్వీట్లు మరియు స్నాక్స్ కోసం చిన్న 6" గుండ్రని ప్లేట్.',
     '6 Inch (SI206)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si206_6_round.jpg', 'SI206 • Snack & Tiffin', 4.8, 64, 0),

    ('SI309 - 9" Round Lip Plate', 'SI309 - 9" రౌండ్ లిప్ ప్లేట్', 'round_plates',
     'Elegant 9" round plate with wide flat lip rim for effortless holding and fine-dining presentation.',
     'పట్టుకోవడానికి సులభమైన వెడల్పాటి అంచు గల 9" రౌండ్ లిప్ ప్లేట్.',
     '9 Inch Lip (SI309)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si309_9_round_lip.jpg', 'SI309 • Lip Rim', 4.9, 71, 0),

    ('SI306 - 6" Round Lip Plate', 'SI306 - 6" రౌండ్ లిప్ ప్లేట్', 'round_plates',
     'Stylish 6" round plate featuring a wide classic lip rim for starters, desserts and side dishes.',
     'స్టార్టర్స్ మరియు డెజర్ట్‌ల కోసం ఆకర్షణీయమైన 6" రౌండ్ లిప్ ప్లేట్.',
     '6 Inch Lip (SI306)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si306_6_round_lip.jpg', 'SI306 • Lip Rim', 4.8, 53, 0),

    # ==================== SHEET 2: TRAYS (5) ====================
    ('SI69D - 6x9" Tray', 'SI69D - 6x9" ట్రే', 'trays',
     'Durable 6"×9" rectangular serving tray for snacks, rolls, sweets, combos and takeaway catering.',
     'స్నాక్స్, స్వీట్లు మరియు క్యాటరింగ్ వడ్డింపుల కోసం బలమైన 6x9" ట్రే.',
     '6x9 Inch (SI69D)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si69d_6x9_tray.jpg', 'SI69D • Tray', 4.9, 61, 0),

    ('SI613 - 11x13" Tray', 'SI613 - 11x13" ట్రే', 'trays',
     'Large 11"×13" heavy-duty serving tray for buffet counters, sweets platters and grand catering.',
     'బఫే మరియు స్వీట్ ప్లాటర్స్ కోసం పెద్ద 11x13" ట్రే.',
     '11x13 Inch (SI613)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si613_11x13_tray.jpg', 'SI613 • Large Tray', 4.9, 52, 0),

    ('SI614 - 10x14" Tray', 'SI614 - 10x14" ట్రే', 'trays',
     'Extra-large 10"×14" sleek natural platter tray ideal for catering displays, feasts and banquet service.',
     'పెద్ద విందులు మరియు క్యాటరింగ్ డిస్‌ప్లే కోసం 10x14" ట్రే.',
     '10x14 Inch (SI614)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si614_10x14_tray.jpg', 'SI614 • Banquet Tray', 4.9, 59, 0),

    ('SI624 - 2x4" Tray', 'SI624 - 2x4" ట్రే', 'trays',
     'Compact 2"×4" mini rectangular tray for chutneys, sauces, tastings, starters and small desserts.',
     'చట్నీలు, సాస్‌లు మరియు స్టార్టర్స్ కోసం చిన్న 2x4" ట్రే.',
     '2x4 Inch (SI624)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si624_2x4_tray.jpg', 'SI624 • Mini Tray', 4.8, 44, 0),

    ('SI133 - 13" x 3.5" Sushi Tray', 'SI133 - 13"x3.5" సుషీ ట్రే', 'trays',
     'Sleek long 13"×3.5" natural leaf sushi & appetizer boat tray for modern parties, hotels & restaurants.',
     'హోటళ్ళు, రెస్టారెంట్లు మరియు పార్టీల కోసం 13x3.5" పొడవైన సుషీ ట్రే.',
     '13x3.5 Inch (SI133)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si133_sushi_tray.jpg', 'SI133 • Sushi Tray', 4.9, 48, 0),

    # ==================== SHEET 2: BOWLS (11) ====================
    ('SI408 - 8" Square Deep Bowl', 'SI408 - 8" స్క్వేర్ డీప్ బౌల్', 'bowls',
     'Extra deep 8" square serving bowl for biryani, pulihora, salads, curries and shared feast dishes.',
     'బిర్యానీ, పులిహోర, సలాడ్స్ మరియు కూరల కోసం లోతైన 8" చతురస్ర గిన్నె.',
     '8 Inch Deep (SI408)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si408_8_sq_deep_bowl.jpg', 'SI408 • Deep Bowl', 4.9, 69, 0),

    ('SI468 - 6"x8" Square Bowl', 'SI468 - 6"x8" స్క్వేర్ బౌల్', 'bowls',
     'Generous 6"×8" square-rectangular deep bowl ideal for pasta, noodles, curries and full rice meals.',
     'పాస్తా, నూడిల్స్ మరియు భోజన వడ్డింపుల కోసం 6x8" లోతైన బౌల్.',
     '6x8 Inch (SI468)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si468_6x8_sq_bowl.jpg', 'SI468 • Bowl', 4.8, 54, 0),

    ('SI465 - 6.5" Pyramid Bowl', 'SI465 - 6.5" పిరమిడ్ బౌల్', 'bowls',
     'Designer 6.5" geometric pyramid-shaped natural bowl. Standout presentation for caterers & events.',
     'క్యాటరింగ్ మరియు వేడుకలకు ప్రత్యేక ఆకర్షణ నిచ్చే 6.5" పిరమిడ్ బౌల్.',
     '6.5 Inch (SI465)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si465_65_pyramid_bowl.jpg', 'SI465 • Designer', 4.9, 63, 0),

    ('SI406 - 6" Square Bowl', 'SI406 - 6" స్క్వేర్ బౌల్', 'bowls',
     'Spacious 6" square bowl for gravies, curd rice, fruit salads, desserts and soups.',
     'గ్రేవీలు, పెరుగు అన్నం, ఫ్రూట్ సలాడ్ కోసం 6" చతురస్ర గిన్నె.',
     '6 Inch (SI406)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si406_6_sq_bowl.jpg', 'SI406 • Bowl', 4.8, 57, 0),

    ('SI405 - 5" Square Bowl', 'SI405 - 5" స్క్వేర్ బౌల్', 'bowls',
     'Popular 5" square deep bowl for sambar, rasam, dal, curries, sweets and payasam.',
     'సాంబార్, రసం, పప్పు మరియు పాయసం కోసం 5" చతురస్ర గిన్నె.',
     '5 Inch (SI405)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si405_5_sq_bowl.jpg', 'SI405 • Bowl', 4.9, 75, 0),

    ('SI406 - 4" Square Bowl', 'SI406 - 4" స్క్వేర్ బౌల్', 'bowls',
     'Stylish 4" square bowl with modern finish. Great for ice cream, desserts, dips and gravies.',
     'ఐస్ క్రీమ్, డెజర్ట్‌లు మరియు పచ్చళ్ళ కోసం 4" చతురస్ర గిన్నె.',
     '4 Inch (SI406)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si406_4_sq_bowl.jpg', 'SI406 • Dessert Bowl', 4.8, 68, 0),

    ('SI306 - 3" Square Bowl', 'SI306 - 3" స్క్వేర్ బౌల్', 'bowls',
     'Cute 3" mini square bowl ideal for chutneys, pickles, dips, sauces and sweet tastings.',
     'పచ్చళ్ళు, చట్నీలు, సాస్‌లు మరియు స్వీట్ల కోసం చిన్న 3" చతురస్ర గిన్నె.',
     '3 Inch (SI306)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si306_3_sq_bowl.jpg', 'SI306 • Mini Bowl', 4.8, 45, 0),

    ('SI525 - 2.5" Round Bowl', 'SI525 - 2.5" రౌండ్ బౌల్', 'bowls',
     'Mini 2.5" round palm leaf dip bowl for chutney, raita, ghee, pickle and spice servings.',
     'చట్నీ, రైతా, నెయ్యి మరియు పచ్చళ్ళ కోసం 2.5" రౌండ్ బౌల్.',
     '2.5 Inch (SI525)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si525_25_round_bowl.jpg', 'SI525 • Dip Bowl', 4.8, 49, 0),

    ('SI535 - 3.5" Round Bowl', 'SI535 - 3.5" రౌండ్ బౌల్', 'bowls',
     'Leak-proof 3.5" round bowl for dal, sambar, rasam, payasam, curd and sweet servings.',
     'పప్పు, సాంబార్, రసం మరియు పాయసం కోసం లీక్-ప్రూఫ్ 3.5" రౌండ్ బౌల్.',
     '3.5 Inch (SI535)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si535_35_round_bowl.jpg', 'SI535 • Curry Bowl', 4.9, 112, 1),

    ('SI505 - 5" Round Bowl', 'SI505 - 5" రౌండ్ బౌల్', 'bowls',
     'Deep 5" round bowl for soups, biryani portions, pulihora, curd rice and generous curries.',
     'సూప్స్, బిర్యానీ మరియు పులిహోర కోసం లోతైన 5" గుండ్రని గిన్నె.',
     '5 Inch (SI505)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si505_5_round_bowl.jpg', 'SI505 • Extra Deep', 4.9, 89, 0),

    ('SI585 - 8" Round Salad Bowl', 'SI585 - 8" రౌండ్ సలాడ్ బౌల్', 'bowls',
     'Wide 8" round salad & serving bowl perfect for buffets, fruits, salads and family dining.',
     'బఫే, సలాడ్స్ మరియు ఫ్రూట్స్ కోసం పెద్ద 8" రౌండ్ సలాడ్ బౌల్.',
     '8 Inch (SI585)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si585_8_salad_bowl.jpg', 'SI585 • Salad Bowl', 4.9, 64, 0),

    # ==================== SHEET 3: ASSORTED SHAPES & CUTLERY (9) ====================
    ('HP65 - 6x6.5" Heart Shaped Plate', 'HP65 - 6x6.5" హార్ట్ షేప్ ప్లేట్', 'assorted',
     'Charming 6"×6.5" heart-shaped eco plate ideal for weddings, anniversaries, receptions and dessert tables.',
     'వివాహాలు, రిసెప్షన్లు మరియు డెజర్ట్ టేబుల్స్ కోసం ఆకర్షణీయమైన హార్ట్ షేప్ ప్లేట్.',
     '6x6.5 Inch (HP65)', 50, 0.0, 0.0, 1, '/static/assets/images/products/hp65_heart.jpg', 'HP65 • Heart Shape', 4.9, 82, 0),

    ('OP10 - 10x6.5" Oval Bowl', 'OP10 - 10x6.5" ఓవల్ బౌల్', 'assorted',
     'Smooth 10"×6.5" oval serving bowl for starters, biryanis, salads, gravies and buffet platters.',
     'స్టార్టర్స్, బిర్యానీ మరియు సలాడ్స్ కోసం సొగసైన 10x6.5" ఓవల్ బౌల్.',
     '10x6.5 Inch (OP10)', 50, 0.0, 0.0, 1, '/static/assets/images/products/op10_oval_bowl.jpg', 'OP10 • Oval', 4.9, 67, 0),

    ('DI24 - 12" Round 4CP Plate', 'DI24 - 12" రౌండ్ 4CP కంపార్ట్‌మెంట్ ప్లేట్', 'assorted',
     'Heavy-duty 12" round 4-compartment thali plate. Keeps rice, sambar, curries and sweets neatly separated.',
     'అన్నం, సాంబార్, కూరలు మరియు స్వీట్లు విడిగా ఉంచే 12" రౌండ్ 4-కంపార్ట్‌మెంట్ ప్లేట్.',
     '12 Inch 4CP (DI24)', 50, 0.0, 0.0, 1, '/static/assets/images/products/di24_12_round_4cp.jpg', 'DI24 • 4 Compartment', 5.0, 134, 1),

    ('DI03 - 10" Round 3CP Plate', 'DI03 - 10" రౌండ్ 3CP కంపార్ట్‌మెంట్ ప్లేట్', 'assorted',
     'Convenient 10" round 3-compartment divider plate. Perfect for lunches, canteens, tiffins and weddings.',
     'భోజనం, టిఫిన్ మరియు వివాహాలకు అనువైన 10" రౌండ్ 3-కంపార్ట్‌మెంట్ ప్లేట్.',
     '10 Inch 3CP (DI03)', 50, 0.0, 0.0, 1, '/static/assets/images/products/di03_10_round_3cp.jpg', 'DI03 • 3 Compartment', 4.9, 108, 1),

    ('HI3 - 10" Heart 3CP Plate', 'HI3 - 10" హార్ట్ 3CP ప్లేట్', 'assorted',
     'Unique 10" heart-shaped 3-compartment plate — favorite for kids parties, engagements & special events.',
     'పిల్లల పార్టీలు మరియు ప్రత్యేక వేడుకలకు 10" హార్ట్ షేప్ 3-కంపార్ట్‌మెంట్ ప్లేట్.',
     '10 Inch 3CP (HI3)', 50, 0.0, 0.0, 1, '/static/assets/images/products/hi3_10_heart_3cp.jpg', 'HI3 • Heart 3CP', 4.9, 77, 0),

    ('SI610 - 6"x10" 2CP Tray', 'SI610 - 6"x10" 2CP ట్రే', 'assorted',
     'Smart 6"×10" 2-compartment serving tray — ideal for snack + chutney, dosa + sambar or combo meals.',
     'స్నాక్స్ + చట్నీ లేదా టిఫిన్ + సాంబార్ కోసం 6x10" 2-కంపార్ట్‌మెంట్ ట్రే.',
     '6x10 Inch 2CP (SI610)', 50, 0.0, 0.0, 1, '/static/assets/images/products/si610_6x10_2cp_tray.jpg', 'SI610 • 2 Compartment', 4.9, 72, 0),

    ('TI14 - 10" x 14" 6CP Tray', 'TI14 - 10"x14" 6CP ట్రే', 'assorted',
     'Grand 10"×14" 6-compartment traditional feast tray for full Andhra meals, thalis, marriages & corporate dining.',
     'ఆంధ్ర విందు భోజనం మరియు వివాహాల కోసం 10x14" 6-కంపార్ట్‌మెంట్ గ్రాండ్ ట్రే.',
     '10x14 Inch 6CP (TI14)', 50, 0.0, 0.0, 1, '/static/assets/images/products/ti14_10x14_6cp_tray.jpg', 'TI14 • 6 Compartment', 5.0, 149, 1),

    ('TI2 - 10" x 12" 5CP Tray', 'TI2 - 10"x12" 5CP ట్రే', 'assorted',
     'Sturdy 10"×12" 5-compartment thali meal tray ideal for catering, hostels, temple anna-prasadam and weddings.',
     'క్యాటరింగ్, హాస్టల్స్ మరియు అన్నదానాలకు అనువైన 10x12" 5-కంపార్ట్‌మెంట్ ట్రే.',
     '10x12 Inch 5CP (TI2)', 50, 0.0, 0.0, 1, '/static/assets/images/products/ti2_10x12_5cp_tray.jpg', 'TI2 • 5 Compartment', 4.9, 115, 1),

    ('SP01 - 6" Areca Spoon', 'SP01 - 6" అరెకా స్పూన్ (చెంచా)', 'assorted',
     '100% natural, smooth, sturdy 6" areca palm leaf spoon. Biodegradable, chemical-free & splinter-free.',
     '100% సహజమైన, బలమైన మరియు రసాయన రహిత 6" అరెకా ఆకు స్పూన్.',
     '6 Inch (SP01)', 50, 0.0, 0.0, 1, '/static/assets/images/products/sp01_6_areca_spoon.jpg', 'SP01 • Eco Spoon', 4.9, 91, 1),

    # ==================== SHEET 4: ISTHAR AKKULU — LEAF PLATES (13) ====================
    ('Isthar Akkulu - 10 Inch (Brown)', 'ఇస్తరాకులు - 10 అంగుళాలు (బ్రౌన్)', 'leaf_plates',
     'Traditional stitched natural leaf plate (Isthar Aku) in 10" Brown finish. 100% biodegradable and pure for tiffins, prasadam & functions.',
     'సంప్రదాయ సహజ ఆకు ఇస్తరాకు — 10 అంగుళాలు (బ్రౌన్). టిఫిన్ మరియు ప్రసాదం కోసం స్వచ్ఛమైన ఎంపిక.',
     '10 Inch • Brown', 50, 0.0, 0.0, 1, '/static/assets/images/products/isthar_leaf_plate.jpg', 'Leaf Plate • Brown', 4.9, 88, 0),

    ('Isthar Akkulu - 14 Inch (Brown)', 'ఇస్తరాకులు - 14 అంగుళాలు (బ్రౌన్)', 'leaf_plates',
     'Traditional 14" Brown stitched leaf plate (Isthar Aku). Ideal for South Indian meals, pujas, temple feasts & marriages.',
     'దక్షిణ భారత భోజనం, పూజలు మరియు శుభకార్యాల కోసం 14" బ్రౌన్ ఇస్తరాకు.',
     '14 Inch • Brown', 50, 0.0, 0.0, 1, '/static/assets/images/products/isthar_leaf_front.jpg', 'Leaf Plate • Popular', 5.0, 132, 1),

    ('Isthar Akkulu - 14 Inch (White)', 'ఇస్తరాకులు - 14 అంగుళాలు (వైట్)', 'leaf_plates',
     'Premium 14" White finished stitched leaf plate (Isthar Aku) for traditional feasts, ceremonies and bulk orders.',
     'విందు భోజనం మరియు వేడుకల కోసం ప్రీమియం 14" వైట్ ఇస్తరాకు.',
     '14 Inch • White', 50, 0.0, 0.0, 1, '/static/assets/images/products/isthar_leaf_plate.jpg', 'Leaf Plate • White', 4.9, 96, 0),

    ('Isthar Akkulu - 15 Inch (Brown)', 'ఇస్తరాకులు - 15 అంగుళాలు (బ్రౌన్)', 'leaf_plates',
     'Spacious 15" Brown natural leaf plate (Isthar Aku). Great for traditional pankthi bhojanam and catering events.',
     'పంక్తి భోజనం మరియు క్యాటరింగ్ కోసం పెద్ద 15" బ్రౌన్ ఇస్తరాకు.',
     '15 Inch • Brown', 50, 0.0, 0.0, 1, '/static/assets/images/products/isthar_leaf_front.jpg', 'Leaf Plate • Brown', 4.9, 84, 0),

    ('Isthar Akkulu - 15 Inch (White)', 'ఇస్తరాకులు - 15 అంగుళాలు (వైట్)', 'leaf_plates',
     'Spacious 15" White natural leaf plate (Isthar Aku). Clean, hygienic and eco-friendly for grand functions.',
     'శుభకార్యాలు మరియు వివాహాల కోసం శుభ్రమైన 15" వైట్ ఇస్తరాకు.',
     '15 Inch • White', 50, 0.0, 0.0, 1, '/static/assets/images/products/isthar_leaf_plate.jpg', 'Leaf Plate • White', 4.9, 79, 0),

    ('Isthar Akkulu - 16 Inch (Brown) Sitting', 'ఇస్తరాకులు - 16 అంగుళాలు (బ్రౌన్) సిట్టింగ్', 'leaf_plates',
     'Heavy-duty 16" Brown Sitting style Isthar Aku leaf plate. Specially crafted for traditional seated pankthi bhojanam.',
     'సాంప్రదాయ కూర్చుని తినే పంక్తి భోజనం కోసం ప్రత్యేకమైన 16" బ్రౌన్ సిట్టింగ్ ఇస్తరాకు.',
     '16 Inch • Brown Sitting', 50, 0.0, 0.0, 1, '/static/assets/images/products/isthar_leaf_front.jpg', 'Sitting Leaf Plate', 5.0, 121, 1),

    ('Isthar Akkulu - 16 Inch (White) Sitting', 'ఇస్తరాకులు - 16 అంగుళాలు (వైట్) సిట్టింగ్', 'leaf_plates',
     'Heavy-duty 16" White Sitting style Isthar Aku leaf plate. Clean finish crafted for traditional seated wedding feasts.',
     'వివాహ పంక్తి భోజనాలకు అనువైన 16" వైట్ సిట్టింగ్ ఇస్తరాకు.',
     '16 Inch • White Sitting', 50, 0.0, 0.0, 1, '/static/assets/images/products/isthar_leaf_plate.jpg', 'Sitting Leaf Plate', 4.9, 98, 0),

    ('Isthar Akkulu - 16 Inch (Brown)', 'ఇస్తరాకులు - 16 అంగుళాలు (బ్రౌన్)', 'leaf_plates',
     'Large 16" Brown natural leaf plate (Isthar Aku) for traditional feasts, weddings and festivals across India.',
     'వివాహాలు మరియు పండుగల కోసం పెద్ద 16" బ్రౌన్ ఇస్తరాకు.',
     '16 Inch • Brown', 50, 0.0, 0.0, 1, '/static/assets/images/products/isthar_leaf_front.jpg', 'Leaf Plate • Brown', 4.9, 105, 0),

    ('Isthar Akkulu - 16 Inch (White)', 'ఇస్తరాకులు - 16 అంగుళాలు (వైట్)', 'leaf_plates',
     'Large 16" White natural leaf plate (Isthar Aku). Eco-friendly and leak-resistant for full traditional meals.',
     'పూర్తి సాంప్రదాయ భోజనం కోసం పెద్ద 16" వైట్ ఇస్తరాకు.',
     '16 Inch • White', 50, 0.0, 0.0, 1, '/static/assets/images/products/isthar_leaf_plate.jpg', 'Leaf Plate • White', 4.9, 91, 0),

    ('Isthar Akkulu - 18 Inch (Brown) Sitting', 'ఇస్తరాకులు - 18 అంగుళాలు (బ్రౌన్) సిట్టింగ్', 'leaf_plates',
     'Extra-large 18" Brown Sitting style Isthar Aku leaf plate. Ideal for grand Andhra wedding seated pankthi bhojanam.',
     'గ్రాండ్ వివాహ పంక్తి భోజనాల కోసం అతి పెద్ద 18" బ్రౌన్ సిట్టింగ్ ఇస్తరాకు.',
     '18 Inch • Brown Sitting', 50, 0.0, 0.0, 1, '/static/assets/images/products/isthar_leaf_plate.jpg', '18" Sitting • Brown', 5.0, 114, 1),

    ('Isthar Akkulu - 18 Inch (White) Sitting', 'ఇస్తరాకులు - 18 అంగుళాలు (వైట్) సిట్టింగ్', 'leaf_plates',
     'Extra-large 18" White Sitting style Isthar Aku leaf plate. Pure traditional dining for weddings and temple functions.',
     'వివాహాలు మరియు ఆలయ అన్నదానాలకు 18" వైట్ సిట్టింగ్ ఇస్తరాకు.',
     '18 Inch • White Sitting', 50, 0.0, 0.0, 1, '/static/assets/images/products/isthar_leaf_front.jpg', '18" Sitting • White', 4.9, 95, 0),

    ('Isthar Akkulu - 18 Inch (Brown)', 'ఇస్తరాకులు - 18 అంగుళాలు (బ్రౌన్)', 'leaf_plates',
     'Jumbo 18" Brown natural leaf plate (Isthar Aku). Maximum space for grand multi-item wedding & festive feasts.',
     'పెద్ద విందు భోజనాల కోసం జంబో 18" బ్రౌన్ ఇస్తరాకు.',
     '18 Inch • Brown', 50, 0.0, 0.0, 1, '/static/assets/images/products/isthar_leaf_plate.jpg', '18" Jumbo • Brown', 4.9, 89, 0),

    ('Isthar Akkulu - 18 Inch (White)', 'ఇస్తరాకులు - 18 అంగుళాలు (వైట్)', 'leaf_plates',
     'Jumbo 18" White natural leaf plate (Isthar Aku). Hygienic, sturdy and 100% compostable for large functions.',
     'పెద్ద వేడుకల కోసం శుభ్రమైన జంబో 18" వైట్ ఇస్తరాకు.',
     '18 Inch • White', 50, 0.0, 0.0, 1, '/static/assets/images/products/isthar_leaf_front.jpg', '18" Jumbo • White', 4.9, 86, 0),
]


def default_settings():
    return {
        'delivery_fee': '0',
        'free_delivery_threshold': '0',
        'min_order_amount': '0',
        'bulk_discount_pct': '0',
        'bulk_discount_threshold': '0',
        'gst_enabled': '0',
        'gst_rate': '0',
        'referrer_reward_amt': '0',
        'friend_reward_amt': '0',
        'opening_hours': '7:30 AM - 9:00 PM (Monday - Sunday)',
        'business_name': 'SRI LAKSHMI GANAPATHI - ECO PLATES MANUFACTURERS',
        'business_tagline': 'Sustainable. Natural. Pure.',
        'business_address': '8-176, Block 3, Sunkaravaari Thota, Madhepalli Road, Eluru, Eluru District, Andhra Pradesh 534001',
        'business_phones': '9849052800, 8309729149, 9642677869',
        'owner_mobile': '9849052800',
        'company_email': 'Slgmanufacturers@gmail.com',
        'advance_upi_id': '9849052800-2@ybl',
        'delivery_coverage': 'All India Delivery',
        'site_url': 'https://slgeco.com'
    }


def init_database():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # Users table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        full_name TEXT NOT NULL,
        mobile TEXT UNIQUE NOT NULL,
        email TEXT,
        password_hash TEXT NOT NULL,
        role TEXT DEFAULT 'customer',
        referral_code TEXT UNIQUE NOT NULL,
        referred_by TEXT,
        wallet_balance REAL DEFAULT 0.0,
        addresses TEXT DEFAULT '[]',
        created_at TEXT NOT NULL
    )
    ''')

    # Products table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        name_te TEXT NOT NULL,
        category TEXT NOT NULL,
        description TEXT,
        description_te TEXT,
        size TEXT NOT NULL,
        pack_size INTEGER DEFAULT 50,
        price REAL DEFAULT 0.0,
        price_per_piece REAL DEFAULT 0.0,
        in_stock INTEGER DEFAULT 1,
        image_url TEXT,
        badge TEXT,
        rating REAL DEFAULT 4.9,
        reviews_count INTEGER DEFAULT 45,
        is_bestseller INTEGER DEFAULT 0
    )
    ''')

    # Orders table (includes customer_email for Gmail status notifications)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS orders (
        id TEXT PRIMARY KEY,
        user_id INTEGER,
        customer_name TEXT NOT NULL,
        customer_mobile TEXT NOT NULL,
        customer_email TEXT,
        customer_address TEXT NOT NULL,
        delivery_notes TEXT,
        items_json TEXT NOT NULL,
        subtotal REAL DEFAULT 0.0,
        bulk_discount REAL DEFAULT 0.0,
        coupon_code TEXT,
        coupon_discount REAL DEFAULT 0.0,
        referral_credit_used REAL DEFAULT 0.0,
        delivery_fee REAL DEFAULT 0.0,
        gst_amount REAL DEFAULT 0.0,
        total_amount REAL DEFAULT 0.0,
        payment_mode TEXT DEFAULT 'COD',
        payment_status TEXT DEFAULT 'Cash on Delivery',
        upi_ref_id TEXT,
        order_status TEXT DEFAULT 'Placed',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    ''')

    # Coupons table (retained for compatibility)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS coupons (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT UNIQUE NOT NULL,
        description TEXT,
        discount_type TEXT NOT NULL,
        discount_value REAL NOT NULL,
        min_order REAL DEFAULT 0.0,
        start_date TEXT,
        end_date TEXT,
        usage_limit INTEGER DEFAULT 1000,
        times_used INTEGER DEFAULT 0,
        first_order_only INTEGER DEFAULT 0,
        category_limit TEXT DEFAULT 'all',
        is_active INTEGER DEFAULT 1,
        show_banner INTEGER DEFAULT 1,
        banner_text TEXT
    )
    ''')

    # Referrals table (retained for compatibility)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS referrals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        referrer_user_id INTEGER NOT NULL,
        referred_user_id INTEGER NOT NULL,
        referrer_reward REAL DEFAULT 0.0,
        friend_reward REAL DEFAULT 0.0,
        status TEXT DEFAULT 'pending',
        order_id TEXT,
        created_at TEXT NOT NULL,
        completed_at TEXT
    )
    ''')

    # Enquiries table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS enquiries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        mobile TEXT NOT NULL,
        event_type TEXT,
        event_date TEXT,
        quantity TEXT,
        message TEXT,
        status TEXT DEFAULT 'New',
        created_at TEXT NOT NULL
    )
    ''')

    # Settings table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )
    ''')

    # Notifications table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS notifications (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        type TEXT NOT NULL,
        title TEXT NOT NULL,
        message TEXT NOT NULL,
        target TEXT DEFAULT 'owner',
        target_id TEXT,
        data_json TEXT,
        is_read INTEGER DEFAULT 0,
        created_at TEXT NOT NULL
    )
    ''')

    conn.commit()

    for k, v in default_settings().items():
        cursor.execute('INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)', (k, v))

    # Seed Admin / Team Account
    owner_hash = generate_password_hash('Slg@13072026')
    owner_addresses = json.dumps([
        {
            "id": 1,
            "type": "Factory / Office",
            "name": "SLG",
            "mobile": "9849052800",
            "address": "8-176, Block 3, Sunkaravaari Thota, Madhepalli Road, Eluru, Andhra Pradesh - 534001",
            "is_default": True
        }
    ])
    cursor.execute('''
    INSERT OR REPLACE INTO users (id, username, full_name, mobile, email, password_hash, role, referral_code, wallet_balance, addresses, created_at)
    VALUES (1, 'slgecoplates', 'SLG', '9849052800', 'Slgmanufacturers@gmail.com', ?, 'owner', 'SLG-ECO', 0.0, ?, ?)
    ''', (owner_hash, owner_addresses, datetime.now().isoformat()))

    # Clean demo customers
    cursor.execute("DELETE FROM users WHERE role != 'owner'")

    # Clear products and seed all 54 catalog items
    cursor.execute('DELETE FROM products')
    cursor.executemany('''
    INSERT INTO products (name, name_te, category, description, description_te, size, pack_size, price, price_per_piece, in_stock, image_url, badge, rating, reviews_count, is_bestseller)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', CATALOG_PRODUCTS)

    # Clear dynamic tables so production slate starts clean
    cursor.execute('DELETE FROM coupons')
    cursor.execute('DELETE FROM orders')
    cursor.execute('DELETE FROM enquiries')
    cursor.execute('DELETE FROM notifications')
    cursor.execute('DELETE FROM referrals')
    cursor.execute("DELETE FROM settings WHERE key = 'upi_id'")

    conn.commit()
    conn.close()
    print(f"Database slg_store.db initialized with {len(CATALOG_PRODUCTS)} eco & leaf plate products and clean production slate!")

if __name__ == '__main__':
    init_database()
