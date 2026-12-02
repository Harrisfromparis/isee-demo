# Autism & Me teacher demos

Both narrated walkthroughs use the same Junior Cycle English example. They present each workflow with title cards and on-screen narration text.

- Bealach walks through Start, Take it in, Make sense, Have a go, Show it, and Check and close.
- iLearn walks through lesson intent, curriculum outcome selection, lesson generation, route review, and saving the finished lesson.

Run `python3 render.py` from this directory. The script requires Pillow, DejaVu Sans at the standard Linux font path, and FFmpeg with libflite. It outputs `bealach-user.mp4` and `ilearn-user.mp4`.

## Separate annual licences

- Bealach is a standalone Six Steps UDL lesson planner. Proposed school price: €750 per year for up to 25 teachers.
- iLearn is a standalone UDL Lesson Studio. Proposed individual price: €100 per teacher per year. Quote a school licence separately based on the number of seats.

These are draft offers. This demo branch contains video files' source and does not implement checkout or entitlement provisioning.

## Inclusive education editions

Run `python3 render-bealach-screens.py`, `python3 render-ilearn-screens.py`, then `python3 render-inclusive-demos.py`. The final command creates three `*-inclusive-demo.mp4` videos. Each starts and ends with a six-second title card.

References for the explainer: [CAST UDL Guidelines](https://udlguidelines.cast.org/), [NCCA Junior Cycle English](https://ncca.ie/en/junior-cycle/curriculum-developments/english/), [NCSE whole-school UDL programme](https://ncseproductionsa.blob.core.windows.net/assets/2026/10/NCSE-AR-2025-EN.pdf#page=50), and [Looking at Our School 2022](https://www.gov.ie/en/department-of-education/publications/looking-at-our-school-2022/).
