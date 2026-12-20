# Sri Lakshmi Ganapathi - Eco Plates Manufacturers (All-India Delivery)

[![Python](https://img.shields.io/badge/Python-3.11-blue.svg)](https://python.org)
[![Flask](https://img.shields.io/badge/Flask-3.1-green.svg)](https://flask.palletsprojects.com/)
[![TailwindCSS](https://img.shields.io/badge/TailwindCSS-CDN-38B2AC.svg)](https://tailwindcss.com/)
[![PWA](https://img.shields.io/badge/PWA-Ready-orange.svg)](https://web.dev/progressive-web-apps/)

A modern, mobile-first ordering web application and Progressive Web App (PWA) for **Sri Lakshmi Ganapathi - Eco Plates Manufacturers**.

> **"Sustainable. Natural. Pure."**  
> 54+ varieties of 100% natural, biodegradable areca palm leaf plates, bowls, trays, compartment thalis, spoons, and traditional **Isthar Akkulu** leaf plates — delivered across **all of India**.

---

## 📞 Contact Us & Business Information

- **Website / Custom Domain**: `https://slgeco.com`
- **Brand**: SLG — Sri Lakshmi Ganapathi - Eco Plates Manufacturers
- **Pack Size**: **50 pieces per pack** across all 54 items
- **Payment Policy**:
  - **Eluru**: Cash on Delivery (**COD**) available
  - **All Other Cities / Areas / States**: Advance payment required via official UPI **`9849052800-2@ybl`** (QR code + copy button + UTR submission) after contacting the SLG team for pricing (protects against fake/cancelled outstation COD orders)
- **Pricing**: **Price on Request** — Contact SLG directly for flexible custom pricing
- **Delivery Coverage**: **Pan-India (All India)**

---

## 📦 Complete 54-Item Product Catalog

1. **Square & Rectangle Plates (8)**: SI110 (10"), SI109 (9"), SI108 (8"), SI107 (7"), SI106 (6"), SI105 (5"), SI104 (4"), SI178 (7×8" Rectangle)
2. **Round & Lip Plates (8)**: SI212 (12"), SI210 (10"), SI209 (9"), SI208 (8"), SI207 (7"), SI206 (6"), SI309 (9" Lip), SI306 (6" Lip)
3. **Bowls (11)**: SI408 (8" Sq Deep), SI468 (6×8" Sq), SI465 (6.5" Pyramid), SI406 (6" Sq), SI405 (5" Sq), SI406 (4" Sq), SI306 (3" Sq), SI525 (2.5" Rd), SI535 (3.5" Rd), SI505 (5" Rd), SI585 (8" Rd Salad)
4. **Trays (5)**: SI69D (6×9"), SI613 (11×13"), SI614 (10×14"), SI624 (2×4"), SI133 (13×3.5" Sushi Tray)
5. **Assorted Shapes & Cutlery (9)**: HP65 (6×6.5" Heart), OP10 (10×6.5" Oval), DI24 (12" Rd 4CP), DI03 (10" Rd 3CP), HI3 (10" Heart 3CP), SI610 (6×10" 2CP), TI14 (10×14" 6CP), TI2 (10×12" 5CP), SP01 (6" Areca Spoon)
6. **Isthar Akkulu / Leaf Plates (13)**: 10" Brown, 14" Brown/White, 15" Brown/White, 16" Brown/White (Sitting & Regular), 18" Brown/White (Sitting & Regular)

---

## 📧 Enabling Live Gmail Notifications (Render Environment Variables)

The app sends automatic HTML emails via Gmail SMTP when:
- A customer places a new order ➔ **`Slgmanufacturers@gmail.com`** (and confirmation to the customer's Gmail)
- A customer submits a bulk enquiry ➔ **`Slgmanufacturers@gmail.com`**
- Order status changes to **`Out for Delivery`** ➔ **Customer's Gmail**
- Order status changes to **`Delivered`** ➔ **Customer's Gmail**

### Setup on Render:
1. Enable **2-Step Verification** on the `Slgmanufacturers@gmail.com` Google account.
2. Create a 16-character **Google App Password** at [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords).
3. In **Render Dashboard** ➔ Your Web Service ➔ **Environment**, add:
   - `SMTP_EMAIL` = `Slgmanufacturers@gmail.com`
   - `SMTP_APP_PASSWORD` = `<your-16-character-app-password>`
   - *(Optional HTTPS fallback for Render Free tier if outbound SMTP ports are restricted: set `BREVO_API_KEY` or `RESEND_API_KEY` instead.)*
4. Save changes & redeploy. Use **Settings & Gmail → Send Test Email** in the Admin Hub to verify!

---

## 🚀 Live Hosting & Custom Domain (`slgeco.com`)

- **GitHub Repository**: Rename `Ganapathi-PlateBussinessWebsite` ➔ `slgeco` in **GitHub → Settings → Repository name**, then update local remote:
  `git remote set-url origin https://github.com/yashwanthPathiwada/slgeco.git`
- **Primary Domain**: [https://slgeco.com](https://slgeco.com) *(Current Render origin: [ganapathi-platebussinesswebsite.onrender.com](https://ganapathi-platebussinesswebsite.onrender.com/))*
- **DNS Setup**: Register `slgeco.com`, add `slgeco.com` & `www.slgeco.com` under **Render → Settings → Custom Domains**, add the `A`/`CNAME` records at your registrar, then submit `https://slgeco.com/sitemap.xml` in Google Search Console.
- **SEO Endpoints**: `/robots.txt` and `/sitemap.xml` configured for `https://slgeco.com`
