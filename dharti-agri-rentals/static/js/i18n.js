/* Bilingual English / Hindi (हिंदी) mode for Dharti Agri Rentals.
 * - Persists in localStorage ('dharti_lang') and cookie ('dharti_lang') so Flask
 *   renders <html lang="..."> cleanly on every reload with zero flicker.
 * - Supports full static + dynamic translation, parameterized sentences, and
 *   lossless EN <-> हिंदी toggling across all tabs and open browser windows.
 */

(function () {
  const STORAGE_KEY = "dharti_lang";
  const COOKIE_NAME = "dharti_lang";

  // Exact English -> Simple Hindi dictionary
  const DICT = {
    // Brand & Navbar
    "Dharti Agri Rentals": "धरती एग्री रेंटल्स",
    "Home": "होम",
    "Live Schedule": "लाइव समय-सारणी",
    "Book & My Bills": "बुकिंग और बिल",
    "Customer View": "किसान दृश्य",
    "Admin Console": "एडमिन कंसोल",
    "Call Center": "कॉल सेंटर",
    "Owner Dashboard": "मालिक डैशबोर्ड",
    "Logout": "लॉगआउट",
    "Login / Sign Up": "लॉगिन / साइन अप",
    "Login": "लॉगिन",
    "Sign Up to Book": "बुकिंग के लिए साइन अप करें",
    "Go to Booking Form": "बुकिंग फॉर्म खोलें",

    // Theme toggle
    "Theme": "थीम",
    "Dark": "डार्क",
    "Light": "लाइट",
    "Switch to dark mode": "डार्क मोड चालू करें",
    "Switch to light mode": "लाइट मोड चालू करें",
    "Toggle light / dark theme": "लाइट / डार्क थीम बदलें",

    // Roles
    "customer": "किसान",
    "executive": "कार्यकारी",
    "admin": "एडमिन",
    "owner": "मालिक",

    // Footer
    "— Indore, MP.": "— इंदौर, म.प्र.",
    "Soybean (Monsoon / Kharif) & Wheat (Winter / Rabi) • Operating Hours: 06:00 AM – 08:00 PM • UPI & COD accepted":
      "सोयाबीन (खरीफ / मानसून) एवं गेहूं (रबी / सर्दी) • कार्य समय: सुबह 06:00 – रात 08:00 • UPI एवं COD स्वीकार्य",

    // Home / Hero
    "Soybean & Wheat": "सोयाबीन एवं गेहूं",
    "Reliable farm machines, right on your field, right on time.": "भरोसेमंद कृषि मशीनें, सही समय पर आपके खेत में।",
    "Hire tractors with rotavators, seed drills, combine harvesters, straw reapers, and small tools with trained operators and transparent pricing. Check live machine and operator slots before booking and receive an instant confirmation SMS in simple Hindi.":
      "प्रशिक्षित ऑपरेटर और साफ किराए के साथ ट्रैक्टर + रोटावेटर, सीड ड्रिल, कंबाइन हार्वेस्टर, स्ट्रॉ रीपर और छोटे उपकरण बुक करें। बुकिंग से पहले मशीन और ऑपरेटर की उपलब्धता देखें और तुरंत सरल हिंदी में पुष्टि SMS पाएं।",
    "Book a Machine": "मशीन बुक करें",
    "Open Admin Console": "एडमिन कंसोल खोलें",
    "Open Call Center": "कॉल सेंटर खोलें",
    "Open Owner Dashboard": "मालिक डैशबोर्ड खोलें",
    "Create Account": "खाता बनाएं",
    "View Today's Booked Slots": "आज के बुक स्लॉट देखें",
    "Dharti Fleet Ready": "धरती की उपलब्ध मशीनें",
    "Tractors + Rotavators": "ट्रैक्टर + रोटावेटर",
    "Seed Drills": "सीड ड्रिल",
    "Combine Harvesters": "कंबाइन हार्वेस्टर",
    "Straw Reapers": "स्ट्रॉ रीपर",
    "Trained Operators": "प्रशिक्षित ऑपरेटर",
    "Indore Villages": "इंदौर के गाँव",
    "Transparent Rental Rates": "साफ-सुथरा किराया",
    "Clear billing by hour, acre, or day. Pay easily by UPI or Cash on Delivery (COD).":
      "घंटे, एकड़ या दिन के अनुसार साफ बिल। UPI या नकद (COD) से आसानी से भुगतान करें।",
    "Check Live Machine Availability →": "लाइव मशीन उपलब्धता देखें →",
    "Tractor + Rotavator": "ट्रैक्टर + रोटावेटर",
    "Seed Drill": "सीड ड्रिल",
    "Combine Harvester": "कंबाइन हार्वेस्टर",
    "Small Tools": "छोटे उपकरण",
    "Straw Reaper": "स्ट्रॉ रीपर",
    "/ hour": "/ घंटा",
    "/ acre": "/ एकड़",
    "/ day": "/ दिन",
    "Breaks up soil to prepare your field for sowing. Includes tractor, rotavator, trained operator and diesel.":
      "बुवाई के लिए खेत तैयार करने हेतु मिट्टी भुरभुरी करता है। ट्रैक्टर, रोटावेटर, ऑपरेटर और डीजल शामिल।",
    "Sows soybean or wheat in straight rows at the right depth, pulled by our tractor with an operator.":
      "सोयाबीन या गेहूं को सीधी कतार में सही गहराई पर बोता है। हमारे ट्रैक्टर और ऑपरेटर सहित।",
    "Cuts, threshes and cleans your crop in a single fast pass with our specialist operator.":
      "एक ही बार में फसल की कटाई, गहाई और सफाई करता है। प्रशिक्षित ऑपरेटर सहित।",
    "Battery sprayers (₹500 deposit) and water pumps (₹1,000 deposit) taken home against a refundable deposit.":
      "बैटरी स्प्रेयर (₹500 जमा) और वॉटर पंप (₹1,000 जमा) वापसी योग्य जमा राशि पर घर ले जाएं।",
    "Operator + Diesel Included": "ऑपरेटर + डीजल शामिल",
    "Tractor + Operator Included": "ट्रैक्टर + ऑपरेटर शामिल",
    "Operator Included": "ऑपरेटर शामिल",
    "Refundable Deposit": "वापसी योग्य जमा राशि",
    "Check & Book": "उपलब्धता देखें और बुक करें",

    // Login & Signup
    "Log in as Customer, Admin, or Owner — or register with your phone number.":
      "किसान, एडमिन या मालिक के रूप में लॉगिन करें — या मोबाइल नंबर से नया खाता बनाएं।",
    "Phone Number or Username": "मोबाइल नंबर या यूज़रनेम",
    "Password": "पासवर्ड",
    "e.g. 9826111001, admin, or owner": "जैसे 9826111001, admin, या owner",
    "Enter password": "पासवर्ड दर्ज करें",
    "Sample Login IDs (click to fill):": "सैंपल लॉगिन आईडी (भरने के लिए क्लिक करें):",
    "Customer (Farmer)": "ग्राहक (किसान)",
    "Admin (Full Access)": "एडमिन (पूरा नियंत्रण)",
    "Owner (Reports)": "मालिक (रिपोर्ट्स)",
    "Full Name (किसान का नाम)": "पूरा नाम (किसान का नाम)",
    "Mobile Number (10 digits)": "मोबाइल नंबर (10 अंक)",
    "Village (गाँव)": "गाँव",
    "Select village...": "गाँव चुनें...",
    "Create Password": "पासवर्ड बनाएं",
    "At least 4 characters": "कम से कम 4 अक्षर",
    "Use your phone number and this password to log in anytime.":
      "आप कभी भी अपने मोबाइल नंबर और इस पासवर्ड से लॉगिन कर सकते हैं।",

    // Availability Board
    "Live Machine & Operator Schedule": "मशीन और ऑपरेटर की लाइव समय-सारणी",
    "See which machines and time slots are already booked on any day. Click any":
      "देखें किसी भी दिन कौन-सी मशीन और समय पहले से बुक है। किसी भी",
    "green slot to book it directly.":
      "हरे स्लॉट पर क्लिक करके तुरंत बुक करें।",
    "Date": "तारीख",
    "Machine Type": "मशीन का प्रकार",
    "All Machines & Tools": "सभी मशीनें और उपकरण",
    "Tractor + Rotavator (8)": "ट्रैक्टर + रोटावेटर (8)",
    "Seed Drill (5 + Tractor)": "सीड ड्रिल (5 + ट्रैक्टर)",
    "Combine Harvester (2)": "कंबाइन हार्वेस्टर (2)",
    "Small Tools (Battery Sprayers & Water Pumps)": "छोटे उपकरण (बैटरी स्प्रेयर और वॉटर पंप)",
    "← Prev": "← पिछला",
    "Today": "आज",
    "Next →": "अगला →",
    "Available (click to book)": "खाली (बुक करने हेतु क्लिक करें)",
    "Already Booked": "पहले से बुक",
    "Under Maintenance": "मरम्मत में",
    "Loading schedule...": "समय-सारणी लोड हो रही है...",
    "Machine / Unit": "मशीन / यूनिट",
    "Operators Free": "खाली ऑपरेटर",
    "Free": "खाली",
    "Booked": "बुक",
    "Maint.": "मरम्मत",

    // Customer Portal
    "Farmer Portal": "किसान पोर्टल",
    "Full Day Schedule": "पूरे दिन की सारणी",
    "Print My Clear Bill": "मेरा साफ बिल प्रिंट करें",
    "My Bookings": "मेरी बुकिंग",
    "My Consolidated Bill": "मेरा पूरा बिल",
    "Hindi SMS Inbox": "हिंदी SMS इनबॉक्स",
    "New Machine Booking": "नई मशीन बुकिंग",
    "Farmer Name (किसान का नाम) *": "किसान का नाम *",
    "Mobile Number (SMS जाएगा) *": "मोबाइल नंबर (SMS इसी पर जाएगा) *",
    "Village (गाँव) *": "गाँव *",
    "Crop (फसल) *": "फसल *",
    "Field / Land Size (acres / एकड़) *": "खेत का आकार (एकड़) *",
    "Machine / Service *": "मशीन / सेवा *",
    "Small Tool Type *": "छोटा उपकरण चुनें *",
    "Booking Date *": "बुकिंग की तारीख *",
    "Start Time *": "शुरू करने का समय *",
    "Hours Needed *": "कितने घंटे चाहिए *",
    "Number of Days *": "कितने दिन चाहिए *",
    "Acres to Cover *": "कितने एकड़ का काम *",
    "₹1,000 per hour (includes diesel + operator)": "₹1,000 प्रति घंटा (डीजल + ऑपरेटर शामिल)",
    "₹300 / day • Refundable security deposit added (returned on tool return)":
      "₹300 / दिन • वापसी योग्य जमा राशि जुड़ी (उपकरण लौटाने पर वापस मिलेगी)",
    "Choose Specific Unit (optional)": "विशेष मशीन चुनें (वैकल्पिक)",
    "Auto-assign first available unit": "पहली खाली मशीन अपने आप चुनें",
    "Field Location / Landmark (खेत का पता / नोट)": "खेत का पता / निशान / नोट",
    "e.g. Near Hanuman Mandir, canal road, plot 2": "जैसे हनुमान मंदिर के पास, नहर रोड, खेत नं. 2",
    "Payment Method (भुगतान का तरीका) *": "भुगतान का तरीका *",
    "COD — Cash After Work (नकद)": "COD — काम के बाद नकद",
    "UPI — Pay Online (PhonePe / GPay / Paytm)": "UPI — ऑनलाइन भुगतान (PhonePe / GPay / Paytm)",
    "Pay via UPI to Dharti Agri Rentals": "धरती एग्री रेंटल्स को UPI भुगतान करें",
    "Open UPI App": "UPI ऐप खोलें",
    "I have paid now": "मैंने अभी भुगतान कर दिया है",
    "Optional UTR / UPI reference number": "वैकल्पिक UTR / UPI रेफरेंस नंबर",
    "Confirm Booking & Send Hindi SMS": "बुकिंग पक्की करें और हिंदी SMS भेजें",
    "Confirming & sending Hindi SMS...": "बुकिंग पक्की कर रहे हैं और हिंदी SMS भेज रहे हैं...",
    "Live Availability & Bill Estimate": "लाइव उपलब्धता और अनुमानित बिल",
    "Booked Slots on Selected Date": "चुनी तारीख पर बुक स्लॉट",
    "Full Grid": "पूरी सारणी",
    "Checking machine & operator availability...": "मशीन और ऑपरेटर की उपलब्धता जांची जा रही है...",
    "Loading...": "लोड हो रहा है...",
    "Loading your bookings...": "आपकी बुकिंग लोड हो रही हैं...",
    "Loading your clear consolidated bill...": "आपका पूरा बिल लोड हो रहा है...",
    "Loading SMS messages...": "SMS संदेश लोड हो रहे हैं...",
    "No bookings yet. Book your first machine in the first tab!": "अभी कोई बुकिंग नहीं है। पहले टैब से अपनी पहली मशीन बुक करें!",
    "No jobs billed yet.": "अभी कोई काम बिल नहीं हुआ है।",
    "No SMS messages yet. Book a machine to receive an automatic Hindi confirmation!":
      "अभी कोई SMS नहीं है। मशीन बुक करने पर अपने आप हिंदी पुष्टि SMS आएगा!",
    "Slot Available!": "स्लॉट खाली है!",
    "Ready to book.": "बुकिंग के लिए तैयार।",
    "Slot Unavailable": "स्लॉट उपलब्ध नहीं है",
    "Assigned Unit:": "मशीन यूनिट:",
    "Pulling Tractor:": "खींचने वाला ट्रैक्टर:",
    "Operator Free:": "खाली ऑपरेटर:",
    "Operator:": "ऑपरेटर:",
    "Not needed (take home)": "जरूरी नहीं (घर ले जाएं)",
    "Take-home tool": "घर ले जाने वाला उपकरण",
    "Rate:": "दर:",
    "Quantity:": "मात्रा:",
    "Rental Charge:": "किराया:",
    "Refundable Deposit:": "वापसी योग्य जमा:",
    "Estimated Total": "अनुमानित कुल",
    "Booking Confirmed! (बुकिंग पक्की)": "बुकिंग पक्की हो गई!",
    "Close": "बंद करें",
    "Done": "हो गया",
    "Print Bill": "बिल प्रिंट करें",
    "Pay Pending Amount via UPI": "बाकी राशि UPI से चुकाएं",
    "Scan or Pay via UPI": "स्कैन करें या UPI से भुगतान करें",
    "UPI Reference / UTR Number (optional)": "UPI रेफरेंस / UTR नंबर (वैकल्पिक)",
    "Pay UPI": "UPI भुगतान",
    "Cancel": "रद्द करें",
    "Auto SMS": "ऑटो SMS",
    "Every booking confirmation, payment receipt, and payment reminder is automatically sent in simple Hindi.":
      "हर बुकिंग की पुष्टि, भुगतान रसीद और बकाया रिमाइंडर अपने आप सरल हिंदी में भेजा जाता है।",
    "Consolidated Farmer Statement": "किसान का पूरा एकत्रित बिल",
    "Open Printable Bill": "प्रिंट करने योग्य बिल खोलें",
    "Payment Reminder:": "भुगतान रिमाइंडर:",
    "View Clear Bill": "साफ बिल देखें",
    "UPI / COD received": "UPI / नकद प्राप्त",

    // Admin Console
    "Full access to bookings, machines, 10 operators, running costs, farmer bills, reminders & Hindi SMS log.":
      "सभी बुकिंग, मशीनों, 10 ऑपरेटरों, खर्चों, किसान बिलों, रिमाइंडर और हिंदी SMS लॉग का पूरा नियंत्रण।",
    "+ New Booking": "+ नई बुकिंग",
    "Owner Reports": "मालिक रिपोर्ट्स",
    "Bookings Today": "आज की बुकिंग",
    "Active slots today": "आज के सक्रिय स्लॉट",
    "Fleet Units": "कुल मशीन यूनिट",
    "Tractors, drills, combines, tools": "ट्रैक्टर, ड्रिल, कंबाइन, उपकरण",
    "Operators Active": "सक्रिय ऑपरेटर",
    "Checked at every booking": "हर बुकिंग पर जांच",
    "Pending Dues": "कुल बकाया राशि",
    "Across all farmers": "सभी किसानों का बकाया",
    "Hindi SMS Sent": "भेजे गए हिंदी SMS",
    "Auto-dispatch active": "ऑटो-SMS चालू",
    "Bookings": "बुकिंग",
    "Fleet & Tools": "मशीन और उपकरण",
    "Operators (10)": "ऑपरेटर (10)",
    "Running Costs": "संचालन खर्च",
    "Farmers & Dues": "किसान और बकाया",
    "40 Villages": "40 गाँव",
    "Hindi SMS Log": "हिंदी SMS लॉग",
    "Search": "खोजें",
    "Code, farmer, phone, village...": "कोड, किसान, फोन, गाँव...",
    "Status": "स्थिति",
    "All Statuses": "सभी स्थितियाँ",
    "Confirmed": "पुष्ट",
    "In Progress": "चालू",
    "Completed": "पूर्ण",
    "Cancelled": "रद्द",
    "Payment": "भुगतान",
    "All": "सभी",
    "Unpaid": "बकाया",
    "Partial": "आंशिक",
    "Paid": "चुकाया गया",
    "Filter": "फ़िल्टर",
    "Reset": "रीसेट",
    "No bookings match your filters.": "फ़िल्टर से मेल खाने वाली कोई बुकिंग नहीं मिली।",
    "Machinery & Small Tools Inventory": "मशीन और छोटे उपकरण सूची",
    "+ Add Machine / Tool": "+ मशीन / उपकरण जोड़ें",
    "10 Operators & Daily Schedule": "10 ऑपरेटर और दैनिक समय-सारणी",
    "Schedule Date:": "तारीख:",
    "Record Running Cost": "खर्च दर्ज करें",
    "Machine": "मशीन",
    "Expense Category": "खर्च का प्रकार",
    "Amount (₹)": "राशि (₹)",
    "Description": "विवरण",
    "Add Running Cost": "खर्च जोड़ें",
    "Recent Running Costs": "हाल के खर्च",
    "No running costs recorded yet.": "अभी कोई खर्च दर्ज नहीं किया गया है।",
    "Farmers Directory & Payment Reminders": "किसान सूची और भुगतान रिमाइंडर",
    "Send Hindi Reminder to All Unpaid": "सभी बकाया किसानों को हिंदी रिमाइंडर भेजें",
    "40 Service Villages Near Indore": "इंदौर के 40 सेवा गाँव",
    "Outgoing Hindi SMS Log": "भेजे गए हिंदी SMS का रिकॉर्ड",
    "No outgoing SMS messages logged yet.": "अभी कोई SMS संदेश दर्ज नहीं है।",
    "Record Payment": "भुगतान दर्ज करें",
    "Amount Received (₹)": "प्राप्त राशि (₹)",
    "Method": "तरीका",
    "COD (Cash received)": "COD (नकद प्राप्त)",
    "UPI (Online received)": "UPI (ऑनलाइन प्राप्त)",
    "Reference / Receipt Note": "रेफरेंस / रसीद नोट",
    "Record Payment & Send Hindi Receipt SMS": "भुगतान दर्ज करें और हिंदी रसीद SMS भेजें",
    "Update Booking / Reassign Operator": "बुकिंग अपडेट करें / ऑपरेटर बदलें",
    "Assigned Operator": "नियुक्त ऑपरेटर",
    "No operator": "कोई ऑपरेटर नहीं",
    "Actual Billable Quantity (hours / acres / days)": "वास्तविक मात्रा (घंटे / एकड़ / दिन)",
    "Updating quantity automatically recalculates the bill total.": "मात्रा बदलने पर कुल बिल अपने आप दोबारा जुड़ जाएगा।",
    "Field Notes": "खेत नोट्स",
    "Save Changes": "बदलाव सेव करें",
    "Add Machine or Tool": "नई मशीन या उपकरण जोड़ें",
    "Unit Code *": "यूनिट कोड *",
    "Category *": "श्रेणी *",
    "Display Name *": "नाम *",
    "Brand / Model": "ब्रांड / मॉडल",
    "Deposit (₹, for Small Tools)": "जमा राशि (₹, छोटे उपकरण)",
    "Add to Fleet": "सूची में जोड़ें",
    "Edit": "संपादित",
    "Pay": "भुगतान",
    "Remind": "रिमाइंडर",
    "Bill": "बिल",
    "Clear Bill": "साफ बिल",
    "Remind (Hindi)": "रिमाइंडर (हिंदी)",
    "Settled": "चुकता",
    "Delete": "हटाएं",
    "Mark Maintenance": "मरम्मत में डालें",
    "Mark Active": "सक्रिय करें",
    "Set Leave": "छुट्टी पर",
    "Set Active": "सक्रिय करें",
    "Completely Free": "पूरी तरह खाली",
    "General": "सामान्य",

    // Owner Dashboard
    "Owner Business Dashboard": "मालिक व्यापार डैशबोर्ड",
    "Income, running cost per machine, utilization, and money owed by village.":
      "आय, प्रति मशीन खर्च, उपयोग प्रतिशत और गाँव अनुसार बकाया राशि।",
    "This Week": "इस सप्ताह",
    "This Season": "इस सीज़न",
    "All Crops/Seasons": "सभी फसलें / सीज़न",
    "Rabi (Wheat)": "रबी (गेहूं)",
    "Kharif (Soybean)": "खरीफ (सोयाबीन)",
    "Rental Income": "किराया आय",
    "Running Cost": "संचालन खर्च",
    "Diesel, repairs, wages, oil": "डीजल, मरम्मत, वेतन, ऑयल",
    "Net Profit": "शुद्ध लाभ",
    "Fleet Busy (Avg)": "औसत मशीन व्यस्तता",
    "Money Owed (All Villages)": "कुल बकाया (सभी गाँव)",
    "Income vs Running Cost by Category": "श्रेणी अनुसार आय बनाम खर्च",
    "Money Owed by Village (Top Villages)": "गाँव अनुसार बकाया (प्रमुख गाँव)",
    "Income, Running Cost & How Busy Each Machine Is": "प्रत्येक मशीन की आय, खर्च और व्यस्तता",
    "All Categories": "सभी श्रेणियाँ",
    "Tractors (8)": "ट्रैक्टर (8)",
    "Seed Drills (5)": "सीड ड्रिल (5)",
    "Combine Harvesters (2)": "कंबाइन हार्वेस्टर (2)",
    "Straw Reapers (2)": "स्ट्रॉ रीपर (2)",
    "Battery Sprayers": "बैटरी स्प्रेयर",
    "Water Pumps": "वॉटर पंप",
    "Money Owed by Village": "गाँव अनुसार बकाया राशि",
    "Share These Numbers": "ये आंकड़े शेयर करें",
    "English": "English",
    "Copy Summary": "सारांश कॉपी करें",
    "Share on WhatsApp": "WhatsApp पर शेयर करें",
    "Download CSV": "CSV डाउनलोड करें",
    "Print / Save PDF": "प्रिंट / PDF सेव करें",
    "Running Cost Breakdown": "खर्च का विवरण",
    "Remind Village": "गाँव को रिमाइंडर",
    "No pending village dues!": "किसी भी गाँव में कोई बकाया नहीं है!",
    "All village accounts are completely settled!": "सभी गाँवों के खाते पूरी तरह चुकता हैं!",
    "No running costs recorded in this period.": "इस अवधि में कोई खर्च दर्ज नहीं है।",
    "No data for this period.": "इस अवधि के लिए कोई डेटा उपलब्ध नहीं है।",

    // Bill Page
    "← Back": "← वापस",
    "Print / Save PDF Bill": "बिल प्रिंट / PDF सेव करें",
    "Loading consolidated farmer bill...": "किसान का पूरा बिल लोड हो रहा है...",
    "Billed To": "बिल प्राप्तकर्ता",
    "Payment Reminder (बकाया सूचना):": "भुगतान रिमाइंडर (बकाया सूचना):",
    "All Clear!": "सब चुकता!",
    "No pending balance on this account.": "इस खाते में कोई बकाया राशि नहीं है।",
    "Pay Balance via UPI or Cash": "बाकी राशि UPI या नकद में चुकाएं",
    "Small tool deposits are refunded when tools are returned in good condition.":
      "उपकरण सही स्थिति में लौटाने पर जमा राशि वापस कर दी जाती है।",
    "Payment History": "भुगतान इतिहास",

    // Common Table Headers
    "Code": "कोड",
    "Farmer & Village": "किसान और गाँव",
    "Date & Slot": "तारीख और समय",
    "Machine & Operator": "मशीन और ऑपरेटर",
    "Crop / Qty": "फसल / मात्रा",
    "Total": "कुल",
    "Due": "बकाया",
    "Actions": "कार्य",
    "Action": "कार्य",
    "Job #": "काम #",
    "Booking": "बुकिंग",
    "Crop": "फसल",
    "Acres": "एकड़",
    "Hours": "घंटे",
    "Days": "दिन",
    "Rate": "दर",
    "Deposit": "जमा",
    "Mode": "तरीका",
    "Farmer": "किसान",
    "Phone": "फोन",
    "Village": "गाँव",
    "Jobs": "काम",
    "Billed": "कुल बिल",
    "Balance Due": "शेष बकाया",
    "Reminders": "रिमाइंडर",
    "Tehsil": "तहसील",
    "Distance": "दूरी",
    "Registered": "पंजीकृत",
    "Amount Owed": "बकाया राशि",
    "Unpaid Farmers": "बकाया किसान",
    "Oldest Due": "सबसे पुराना बकाया",
    "Income": "आय",
    "Hours Busy": "व्यस्त घंटे",
    "Utilization": "उपयोग %",
    "Jobs Today": "आज के काम",
    "Model": "मॉडल",
    "Category": "श्रेणी",
    "Machine / Tool": "मशीन / उपकरण",
    "Operator": "ऑपरेटर",
    "Skills": "कौशल",
    "Shift": "शिफ्ट",
    "Hrs Booked": "बुक घंटे",
    "Amount": "राशि",
    "Total Billed": "कुल बिल",
    "Total Paid": "कुल भुगतान",

    // Status & Category Labels
    "Active": "सक्रिय",
    "Maintenance": "मरम्मत में",
    "On Leave": "छुट्टी पर",
    "Retired": "सेवानिवृत्त",
    "Inactive": "निष्क्रिय",
    "Tractor": "ट्रैक्टर",
    "Battery Sprayer": "बैटरी स्प्रेयर",
    "Water Pump": "वॉटर पंप",
    "Diesel": "डीजल",
    "Diesel / Fuel": "डीजल / ईंधन",
    "Repair": "मरम्मत",
    "Repair / Spare Parts": "मरम्मत / पुर्जे",
    "Maintenance / Service": "रखरखाव / सर्विस",
    "Operator Wage": "ऑपरेटर वेतन",
    "Oil & Filter": "ऑयल और फिल्टर",
    "Transport": "परिवहन",
    "Other": "अन्य",
    "Booking Confirmation": "बुकिंग पुष्टि",
    "Payment Reminder": "भुगतान रिमाइंडर",
    "Payment Receipt": "भुगतान रसीद",
    "Status Update": "स्थिति अपडेट",

    // Crops & Tool Options
    "Wheat (गेहूं — Winter / Rabi)": "गेहूं (रबी / सर्दी)",
    "Soybean (सोयाबीन — Monsoon / Kharif)": "सोयाबीन (खरीफ / मानसून)",
    "Gram / Chana (चना)": "चना",
    "Garlic (लहसुन)": "लहसुन",
    "Potato (आलू)": "आलू",
    "Other Crop": "अन्य फसल",
    "Battery Sprayer (₹300/day + ₹500 deposit)": "बैटरी स्प्रेयर (₹300/दिन + ₹500 जमा)",
    "Water Pump (₹300/day + ₹1,000 deposit)": "वॉटर पंप (₹300/दिन + ₹1,000 जमा)",
  };

  // Parameterized dynamic string translators (EN -> HI)
  const PATTERNS = [
    [/^Showing (\d+) unit\(s\) • (\d+) active operators$/, "$1 यूनिट दिखाई जा रही हैं • $2 सक्रिय ऑपरेटर"],
    [/^Out of (\d+) active$/, "कुल $1 सक्रिय में से"],
    [/^Welcome,\s*(.+)$/, "स्वागत है, $1"],
    [/^(\d+) job\(s\) • ([\d.]+) acres$/, "$1 काम • $2 एकड़"],
    [/^Collected:\s*(₹[\d,.]+)$/, "प्राप्त राशि: $1"],
    [/^Across (\d+) village\(s\)$/, "$1 गाँवों में"],
    [/^([\d.]+) machine hrs logged$/, "$1 मशीन घंटे दर्ज"],
    [/^(₹[\d,.]+) owed$/, "$1 बकाया"],
    [/^Gateway:\s*(.+)$/, "गेटवे: $1"],
    [/^(\d+) pending job\(s\)$/, "$1 बकाया काम"],
    [/^Deposits:\s*(₹[\d,.]+)$/, "जमा राशि: $1"],
    [/^Total Jobs:\s*(\d+)$/, "कुल काम: $1"],
    [/^Refundable Deposits Included:\s*(₹[\d,.]+)$/, "वापसी योग्य जमा शामिल: $1"],
    [/^Total Billed:\s*(₹[\d,.]+)$/, "कुल बिल: $1"],
    [/^Total Paid:\s*(₹[\d,.]+)$/, "कुल भुगतान: $1"],
    [/^Balance Due:\s*(₹[\d,.]+)$/, "शेष बकाया: $1"],
    [/^Auto-assign first available \((\d+) free\)$/, "पहली खाली मशीन अपने आप चुनें ($1 खाली)"],
    [/^(\d+) free \(Auto:\s*(.+)\)$/, "$1 खाली (ऑटो: $2)"],
    [/^(₹[\d,.]+) \/ hour \(diesel \+ operator included\)$/, "$1 / घंटा (डीजल + ऑपरेटर शामिल)"],
    [/^(₹[\d,.]+) \/ acre • Time slot auto-estimated$/, "$1 / एकड़ • समय अपने आप अनुमानित"],
    [/^Confirm (₹[\d,.]+) Paid via UPI$/, "UPI से $1 भुगतान पक्का करें"],
    [/^All (\d+) units completely free on (.+)$/, "$2 को सभी $1 यूनिट पूरी तरह खाली हैं"],
    [/^Free at (.+) — Click to book$/, "$1 बजे खाली — बुक करने हेतु क्लिक करें"],
    [/^Hindi SMS Notifications Sent to (.+)$/, "$1 पर भेजे गए हिंदी SMS संदेश"],
    [/^Auto Hindi SMS sent to (.+)$/, "$1 पर भेजा गया ऑटो हिंदी SMS"],
    [/^Consolidated Farmer Statement • Generated:\s*(.+)$/, "किसान का पूरा बिल • तैयार: $1"],
    [/^(₹[\d,.]+) due across (\d+) job\(s\)\.$/, "$2 कामों का कुल $1 बकाया है।"],
    [/^Loading schedule for (.+)\.\.\.$/, "$1 की समय-सारणी लोड हो रही है..."],
    [/^(\d+) of (\d+) operators available at (.+)$/, "$3 बजे $2 में से $1 ऑपरेटर खाली हैं"],
    [/^Assigned Jobs \((.+)\)$/, "दिए गए काम ($1)"],
    [/^(\d+) available$/, "$1 उपलब्ध"],
    [/^Available at (.+) on (.+)$/, "$2 को $1 पर उपलब्ध"],
    [/^Book for (.+)$/, "$1 के लिए बुक करें"],
    [/^No machines are available at (.+)\.$/, "$1 पर कोई मशीन उपलब्ध नहीं है।"],
  ];

  // Reverse map (HI -> EN) for lossless HI -> EN flips on dynamically generated nodes
  const REVERSE_DICT = {};
  Object.keys(DICT).forEach((en) => {
    const hi = DICT[en];
    if (hi && hi !== en && !REVERSE_DICT[hi]) {
      REVERSE_DICT[hi] = en;
    }
  });

  const origTextNodes = new WeakMap();
  const origAttrMap = new WeakMap();
  let observer = null;
  let translating = false;

  function getLang() {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved === "hi" || saved === "en") return saved;
    } catch (_) {}
    const htmlLang = document.documentElement.getAttribute("lang");
    return htmlLang === "hi" ? "hi" : "en";
  }

  function persistLang(lang) {
    try {
      localStorage.setItem(STORAGE_KEY, lang);
    } catch (_) {}
    try {
      document.cookie = `${COOKIE_NAME}=${lang}; path=/; max-age=31536000; SameSite=Lax`;
    } catch (_) {}
  }

  function lookupHindi(raw) {
    if (!raw) return null;
    const norm = raw.replace(/\s+/g, " ").trim();
    if (!norm) return null;
    if (DICT[norm]) return DICT[norm];
    for (const [regex, template] of PATTERNS) {
      if (regex.test(norm)) {
        return norm.replace(regex, template);
      }
    }
    return null;
  }

  function preserveSpacing(orig, replaced) {
    const lead = orig.match(/^\s*/)[0];
    const trail = orig.match(/\s*$/)[0];
    return lead + replaced + trail;
  }

  function applyToTextNode(node, lang) {
    const parent = node.parentElement;
    if (!parent) return;
    const tag = parent.tagName;
    if (
      tag === "SCRIPT" ||
      tag === "STYLE" ||
      tag === "TEXTAREA" ||
      tag === "CODE" ||
      parent.closest(".no-i18n")
    ) {
      return;
    }

    const cur = node.nodeValue;
    if (!cur) return;

    if (lang === "hi") {
      const hit = lookupHindi(cur);
      if (hit) {
        if (!origTextNodes.has(node) || origTextNodes.get(node) !== cur) {
          origTextNodes.set(node, cur);
        }
        node.nodeValue = preserveSpacing(cur, hit);
      }
    } else if (origTextNodes.has(node)) {
      node.nodeValue = origTextNodes.get(node);
    } else {
      const norm = cur.replace(/\s+/g, " ").trim();
      if (norm && REVERSE_DICT[norm]) {
        node.nodeValue = preserveSpacing(cur, REVERSE_DICT[norm]);
      }
    }
  }

  function applyAttrs(el, lang) {
    if (!el || el.nodeType !== 1) return;
    if (el.closest && el.closest(".no-i18n")) return;
    for (const attr of ["placeholder", "title", "aria-label"]) {
      const val = el.getAttribute(attr);
      if (!val) continue;
      let saved = origAttrMap.get(el);
      if (!saved) {
        saved = {};
        origAttrMap.set(el, saved);
      }
      if (lang === "hi") {
        const hit = lookupHindi(val);
        if (hit) {
          if (!saved[attr]) saved[attr] = val;
          el.setAttribute(attr, preserveSpacing(val, hit));
        }
      } else if (saved[attr]) {
        el.setAttribute(attr, saved[attr]);
      }
    }
  }

  function translateTree(root, lang) {
    if (!root || translating) return;
    translating = true;
    try {
      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
      let node;
      while ((node = walker.nextNode())) {
        applyToTextNode(node, lang);
      }
      if (root.querySelectorAll) {
        root.querySelectorAll("[placeholder], [title], [aria-label]").forEach((el) => applyAttrs(el, lang));
      }
      if (root.nodeType === 1) applyAttrs(root, lang);
    } finally {
      translating = false;
    }
  }

  function updateToggleButtons(lang) {
    document.querySelectorAll("[data-lang-switch]").forEach((btn) => {
      const active = btn.dataset.langSwitch === lang;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", String(active));
    });
  }

  function startObserver() {
    if (observer || !document.body) return;
    observer = new MutationObserver((mutations) => {
      if (translating || getLang() !== "hi") return;
      for (const m of mutations) {
        if (m.type === "childList") {
          m.addedNodes.forEach((n) => {
            if (n.nodeType === 3) applyToTextNode(n, "hi");
            else if (n.nodeType === 1) translateTree(n, "hi");
          });
        } else if (m.type === "characterData") {
          applyToTextNode(m.target, "hi");
        }
      }
    });
    observer.observe(document.body, { childList: true, subtree: true, characterData: true });
  }

  function setLang(lang, persist = true) {
    const clean = lang === "hi" ? "hi" : "en";
    if (persist) persistLang(clean);
    document.documentElement.lang = clean;
    document.documentElement.setAttribute("data-lang", clean);
    updateToggleButtons(clean);
    translateTree(document.body, clean);
    document.dispatchEvent(new CustomEvent("dharti:langchange", { detail: { lang: clean } }));
  }

  window.DhartiLang = {
    get: getLang,
    set: (lang) => setLang(lang, true),
    isHindi: () => getLang() === "hi",
    t(text) {
      if (getLang() === "hi") {
        const hit = lookupHindi(text);
        if (hit) return hit;
      }
      return text;
    },
    apply() {
      translateTree(document.body, getLang());
    },
  };

  window.addEventListener("storage", (e) => {
    if (e.key === STORAGE_KEY && (e.newValue === "en" || e.newValue === "hi")) {
      setLang(e.newValue, false);
    }
  });

  function init() {
    const lang = getLang();
    persistLang(lang);
    document.documentElement.lang = lang;
    document.documentElement.setAttribute("data-lang", lang);
    updateToggleButtons(lang);
    startObserver();
    if (lang === "hi") {
      translateTree(document.body, "hi");
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
