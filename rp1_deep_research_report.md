# Deep Research Report: Highest-Impact Feature for Incursion 2027 RP-1 (Autonomous Supplier Payment Assistant)

Small Indian shopkeepers (kiranas, pharmacies, tailors) already receive supplier bills on WhatsApp, yet existing tools fail them because they require manual English data entry and lack automated fraud or rate checks. Building **one unified "Voice-Narrated Pre-Pay Verification Card" inside WhatsApp**—backed by a deterministic risk gate—solves the adoption barrier, catches duplicate/wrong-amount/bank-change fraud in one place, and satisfies every **RP-1** requirement in [Incursion2027_Track1_Rogue_Protocol (1).pdf](file:///C:/Users/Asus/Desktop/Hack/Incursion2027_Track1_Rogue_Protocol%20(1).pdf).

---

## 1. The Single Highest-Impact Feature: "WhatsApp Voice-Narrated Pre-Pay Verification Card"

Instead of building a complex accounting dashboard, focus your entire product on **one closed-loop WhatsApp experience**:

1. **Zero-Friction Ingestion (Where Users Already Are):** The shopkeeper forwards a supplier bill photo, scan, or PDF (Hindi, Marathi, or English) to the assistant on WhatsApp—no separate app login or manual "Review & Save" screen.
2. **Deterministic Risk Gate (Never Let an LLM Move Money Directly):**
   - **Multilingual VLM + Checksum:** Extracts line items, totals, vendor name, and bank/UPI details, then verifies `sum(line_items) + taxes == grand_total`.
   - **Duplicate Shield:** Checks both `vendor + normalized_invoice_no + amount` and perceptual image hashing (pHash) to catch the same paper bill photographed twice.
   - **Anti-BEC Bank/VPA Diff:** Compares extracted bank/UPI details against the Supplier Master (and verifies `name_at_bank` via UPI VPA Name Lookup / Penny Drop in test mode). Any change triggers a hard hold.
   - **PO & Weekly Budget Check:** Matches billed rates/quantities against the order and checks remaining weekly budget.
3. **10-Second Vernacular Voice + 2-Button Approval Card:**
   - The agent sends a **Hindi/Marathi voice note (TTS)** + a **WhatsApp Interactive Card** explaining the exact status in plain language:
     - *Green:* *"Ramesh Traders ka ₹8,500 ka bill order se match ho gaya. Pay karein?"* -> `[✅ Pay ₹8,500]` `[❌ Roko]`
     - *Red/Amber:* *"Savdhaan: Rajesh Pharma ka bill ₹1,200 zyada hai"* OR *"Bank account badal gaya hai — pehle purane number par call karke confirm karein."* -> `[🔍 Hold / Call]` `[❌ Reject]`
   - The owner can tap a button **or reply with a voice note** (*"Haan, bhej do"* / *"Roko"*).
4. **Test-Mode Payment + Plain-Language Log:** Approved payments execute in UPI/payment sandbox (`[TEST MODE]`) and auto-append to an exportable plain-language ledger.

---

## 2. Why This One Feature Solves What Most Users Actually Face

### A. Real-World Pain Points (India MSME Evidence)
- **Messy, fragmented billing:** Micro-retailers receive handwritten *kaccha parchi* slips and WhatsApp bill photos ([voicekhata.com](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQH5__KS94KtNZa2fLM0tKspHLH5HKZx8Ip_aYDbevgH8JIAqwMGRzrOsOE32kqD1weScFVva8oEij7SZ3saOHonqeqFJE2kpGrMa5rmj70OPQKPa5cL2FcWgc5sEFh9TcytS4N5Qw==), [leavetrackr.com](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQE1fcaYS4-iC36mii2VJbIZahnyrs8SN76wj7rGYsoLU2sXxn24xmgEssg0YjQWGHIWDbfJwpXHpFc7cYxkU6T1opLIGmMIYf3qF8lrP2hzi5QRD-Ttfi-mb_9irEF2Ubub9NEzO_CIzJJmwYivR_ElB40zEz0p8biTL_GAX5KeXy688zNNuCO_N1bugWGx)), leading to rate/quantity disputes and duplicate payments.
- **High-cost payment fraud:** RBI data recorded **13.42 lakh UPI fraud cases (₹1,087 crore)** in FY24 and **12.64 lakh cases (₹981 crore)** in FY25 ([idfy.com](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQH6sdnfSz-Ds376HZTDHuakWIu5JRmy00p_zZYIeKijPhiXANO6H27Wwev2VF8OHxwWKmjPnFiDhl_NVBmEHs3A8xjngn_QE08I8XmEaQmTaq_xA1V9pLEPOGs6OY-fhU4fXg1fn66t7x9bAOGal1DdRODQeRoxxDb_snKc)). Grant Thornton Bharat found **50%** of surveyed Indian organizations experienced fraud, with **71%** of cyber incidents involving **Business Email Compromise (BEC)**—the exact "changed bank details" attack targeted by RP-1 ([dqindia.com](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQEKp-NdwYE6rKMxxAoO3hzeke8Q4361E7Jg_1lAzLeqyGstWZomFhDVKx-XN6dKI8N3zCldKk4_yhEM8f7zhj3vYJge4yt8skc1O6L18-viFgcJ7oyHc_JA_5CP4kz42ZsCu3vKy9GkRdFxe22AsFZNln-qzoQ0mqHlD_s2xmYRSSB7T5piPbq2aSIILZcMtsTo9iSO4n3DKTa_AwUYcxpX)).
- **Cash-flow pressure:** **₹7.34 lakh crore** in Indian MSME working capital remains locked in delayed payments as of March 2024 ([fisme.org.in](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQGrZwpYPt5mWvM6i7x5X1YjImuE_ok3knDOyW0rWoW594f6P1HmCeoIyq1yOf8w-srvCMSM9ppW3j3eoBuDT75FFfuvn4UW6BkYf_kb4J2FKY9FcblWM3t14MROd2Li9jjAxTiGG7j9MO3-ERS0ppFjhYh-HzUo-YHtxpr48Na7MrsboAL2acoGN2Zshh8mXb0mhTh9q0njfYXL0Jo4rXN-HHLTKHblqxsNs2B3uS0-8Ma7EZSeb0_B0mBCVm3FroE=)), making accidental overpayments or duplicate payouts painful for small shops.

### B. Why Existing Tools Fail (Market Gap)
| Tool | What It Does Well | Why It Fails for RP-1 Users |
| :--- | :--- | :--- |
| **Khatabook / OkCredit** | Customer *udhaar* tracking, basic UPI payouts | No invoice OCR/PO matching, no duplicate or bank-change fraud checks, no voice approval ([MobiKhata analysis](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQEEUN5-daP5QTf8LrzsdNiVD4z8gyqWSw-O9y8AsOPo-cw6aQ9JwXy4xdpSvfBQQ_IudSYwodmvICscD_Ij36ZLZE0zgqatCnTv3_9eGZubtTq4CjgUivKKBknbjMNiOZagzmSal0YNU9u5fJQmZp7Wb9jWYvu7rOM=)) |
| **Vyapar / myBillBook** | Clean PDF/GST bill OCR, exact invoice # checks | Forces manual "Review & Save" screens; misses near-match/re-photographed duplicates and bank-detail changes; no voice approval ([myBillBook docs](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQF2BZfHi5efuM8x3SBGbBsdSIVkn4e74YAcYMq3Qtkjj97RJqGw901idbwIEv5fshKSd5IwG1gdHEBOAcr412eBLzBhHiIcQB2z0IdvUULyGmXxt5wCj7nRh_YKP7HjJ8tBqc47CUbwEw==)) |
| **RazorpayX / Zoho Books** | `DuplicateShield`, penny drop, maker-checker, bank lock | Requires enterprise/Current Account setup and English dashboards; unusable for a 1-person kirana shop ([RazorpayX DuplicateShield](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQFngXmLX64MT_Kc615i49_weQZg0p8Wgt3JgSsHWV8TjUIs_eC0e3Ab4JUmPC3UpsydLyknR7nR5eAaLX_GpCtmuXnAF7Yz1vLs_1Nzxb_VO9RE9PzskRgXgqOYmJbglbj4rUJ7Mqw8IwPTjRkv84ydZg84mvPpotJgOC6d334FGS-04DnTQ0KreHl771q0TVhavad294m3mfJXtA4547IRcQe22HikwrlcVKusrdhCaHaaZhU=)) |

**Bottom line:** Shopkeepers fall back to WhatsApp + manual UPI because moving bills into a separate accounting app takes too long ([Astra Studio](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQHz1oMY8DUxHwRo0FPTi55x0YxTgbpeP2DS767Lgw52qb1MifBG3-LVfjznUuoXvYm10jPJEmu2QxGh2vv2WZyHMRN0bsH_D4Ci5NuNoI8xWguSNaSBEvVky11cmzXjS058g4QPaCdpsnU3h_Dxx7u0dA==)). Putting the entire verification + approval loop **inside WhatsApp with vernacular voice** bridges the gap between enterprise safety (RazorpayX) and kirana simplicity (Khatabook).

---

## 3. Recommended Tech Stack for the Hackathon MVP

- **Multilingual Invoice Parsing:** **Gemini 2.5 Flash** or **Sarvam Vision 2.1** (Devanagari + English mixed tables) paired with strict deterministic arithmetic validation ([Devanagari OCR-VLM Benchmark](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQHjLSVWZx687mP0R3l6sDuGR--pHcNpezABY7WjCbgGLPvqMJqrv9hsyBMEpiy0K_dGxv4u5C0nCxCc9TaYgOR6CNgUhKjRaqRrg539bO6LUFYyvOpg), [Sarvam Vision](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQEWq7RDG0Rm4Qal-BXnh2ALs2c-QKgwDa6aFqMXnRkCBokiTFlSKNTj7GTyWK5HBPzJRnArFvYu-QwHgE9fGO5N56KOyh84xgBBNHDvnX-nH6SqpXwxq74oyWlJrIxAiA==)).
- **Indian-Language Voice (Hindi & Marathi):** **Bhashini ULCA / Dhruva API** (`16 kHz mono WAV/MP3` for ASR + TTS) with **Sarvam AI (`Saarika`/`Bulbul`)** as a low-latency fallback for Hinglish code-mixing ([Bhashini ULCA](https://meity-auth.ulcacontrib.org/ulca/apis/v0/model/getModelsPipeline)).
- **Approval UX:** **WhatsApp Business Cloud API** Interactive Reply Buttons (max 3 buttons) + voice-note attachments ([WhatsApp Cloud API](https://developers.facebook.com/docs/whatsapp/cloud-api/guides/send-messages)).
- **Payment Sandbox:** **Cashfree Sandbox** (UPI Penny Drop / VPA validation) or **Razorpay Test Mode** ([Cashfree Sandbox](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQGdGwf_2V0RSJn3FSF2IZHqs4mxODEBpOAWnq3YEAIB5xq-QQMXAoaexPsIXZ7OKLbuQsT8oU9CVEJRtW4FYMIqcOsO1OQum2qJz78ARMJPL_aTQGgHkz4DUpP359BLXWpCbJY4KWHsN9O9kmGeML0OZUQkgKCwJE0Xkl5RS0rwSsluDCwoOagkuYyJcjgFlS3diqbNjg==), [Razorpay Test Mode](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQF0kf85PUVXZlTgGjFRnILcQfmNz6aQMQVHbfWIhnTSuhYfH9qIGCy4VSDbbbc0XUjyQT-MCcfgat9-xZq_XFC36nu4boUXhaV_dhBX8tpCtXNJx2N0me1m9dlkQkryIZnxwb08lNpj2rXdTu7BXPLud6xmGM7bnG6uit8=)).

---

## 4. Unresolved / Gaps
- **Handwritten *Kaccha* Bill Benchmarks:** Public benchmarks (Devanagari OCR-VLM, Sarvam Indic OCR Bench) test printed documents, not crumpled/oil-stained handwritten kirana slips; you should test with a small synthetic + photographed *kaccha* bill set for your Must-Show Demo.
- **Bhashini Production SLAs:** Public ULCA/Dhruva docs do not publish p95 latency or uptime SLAs for chained `asr -> nmt -> tts` calls.
- **Micro-Retailer Loss Quantification:** Public surveys quantify ecosystem UPI fraud (₹981 crore in FY25) and MSME delayed receivables (₹7.34 lakh crore), but exact hours/week or % revenue lost per kirana store to duplicate/wrong-amount supplier bills is not published.
