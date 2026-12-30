# Demo script (3 minutes)

## Who does what
- **P1: the customer.** Holds the phone. Uses the recommender, orders, taps "Start next course".
- **P3: the restaurant.** Drives the staff screen on the laptop/projector (kitchen board, alerts, tables, bill).
- **P2: the narrator.** Opens with the problem, explains what's happening, closes.

## The story in one line
One table orders one meal. Watch it move from the customer's phone → the kitchen → the stock room → the bill, all live.

## Setup (5 minutes before, every time)
1. Laptop: start the server (`uvicorn backend.app:app --host 0.0.0.0 --port 8000`).
2. Phone and laptop on **our own hotspot**, not venue Wi-Fi.
3. Laptop browser: open `/staff`, click **Reset demo**, zoom so the back row can read it.
4. Phone: open `http://<laptop-ip>:8000/t/4`. If an old order shows, tap **Hide this order** and refresh.
5. Check: the phone menu shows Paneer Tikka with "Only 3 left". The staff screen shows no orders and no alerts.

## Numbers you'll see (from the seed data)
- Paneer starts at **450 g**, with a low-stock alert at **350 g**.
- The order is Paneer Tikka ×1 (course 1) + Paneer Butter Masala ×1 + Butter Roti ×2 (course 2).
- Stock is taken for both courses when the order is placed: 150 g + 100 g = 250 g, so **200 g of paneer is left**.
  The alert fires, and Paneer Tikka drops to "Only 1 left".
- **Bill:** subtotal ₹580 + CGST ₹14.50 + SGST ₹14.50 = **₹609**.
- **Course 2 timing hint:** Masala takes 15 min and roti 4 min, so "Masala: start now · Roti: start in 11 min".

## The script

| Time | Who | Does | Says |
|---|---|---|---|
| 0:00–0:20 | P2 | — | "In a busy restaurant the menu doesn't know what the kitchen has left, and the kitchen doesn't know when a table is ready for mains. We connected the customer's phone, the kitchen, the stock room and the bill into one live system." |
| 0:20–0:40 | P1 | Taps the example **"Something spicy with paneer, veg, under 250"** | "I just tell it what I want. It only picks from dishes that are actually available, and tells me why each one fits." (Point at "Veg ✓ · Spice 3/3 ✓ · ₹240 ✓".) |
| 0:40–0:55 | P1 | Adds Paneer Tikka, then Paneer Butter Masala and 2 Butter Roti from the menu. Opens the cart | "Starters go in course 1, mains in course 2. Here's the bill with GST before I order: ₹609." Taps **Place order**. |
| 0:55–1:15 | P3 | The order pops up with a beep → **Accept** | "The kitchen gets it instantly. Course 1 is sent to cook. Course 2 is on hold but visible, so the chef can prep." |
| 1:15–1:40 | P3 → P1 | P3 points at the alert card. P1 shows the phone menu | P3: "That order used 250 g of paneer. We're down to 200 g, so the manager is alerted and can see which dishes are affected." P1: "And my phone already shows Paneer Tikka as 'Only 1 left'. At zero, it disappears and the assistant stops suggesting it." |
| 1:40–2:15 | P3 + P1 | P3 marks course 1 Preparing → Ready → Served. P1 taps **Start next course** | P1: "We've finished starters, so I tell the kitchen we're ready." P3: "Course 2 arrives with timing hints: masala now, roti in 11 minutes, so both reach the table hot together." |
| 2:15–2:40 | P3 | Marks course 2 served → Tables → Table 4 → **Bill** → **Mark paid** | "The cashier gets one bill for the table, with CGST and SGST, no service charge. Mark paid, and the table goes to cleaning." |
| 2:40–3:00 | P2 | — | "It runs fully offline on one laptop. The recommender can't make up dishes, because rules decide and stock keeps it honest. Next: learning real cooking times from the kitchen's data." |

## Tips
- **Use the example button**, not typing. It's faster and gives the exact sentence we tested.
- P3 should practise clicking through the course statuses quickly. That's where time goes.
- Speak to the judges, not the screen. Point at the one thing that changed.
- Rehearse with a timer before 11:30, 2:00 and 2:45. Reset between every run.

## If something breaks
| Problem | Do this |
|---|---|
| Phone won't connect | Open `/t/4` in a second laptop tab, side by side with `/staff`. Keep going |
| Recommender gives something odd | Tap the example button again; it's tested to put Paneer Tikka first |
| Server crashes | Restart it, click Reset demo, start the story again from the order |
| Nothing works | Play the 90-second backup video and talk over it |
| A judge asks "what if paneer runs out?" | Place one more Paneer Tikka from a second tab: it shows Sold out on the phone, and the recommender suggests something else |
