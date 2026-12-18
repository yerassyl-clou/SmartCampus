"""Build the English review copies of files 01, 03 and 08 with ReportLab."""

from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph, Table, TableStyle

OUT = Path(__file__).resolve().parent.parent
W, H = A4
X, BODY = 43, W - 86
NAVY, TEAL, INK, GREY = "#123454", "#006F69", "#233B50", "#496279"
PINS = {
    "G": "90d412440b31710298aa1e2bb22361007c4825cb",
    "B": "ff1a6f9244e931282bd78d082758bc3876d87cb6",
    "P": "26cc9ddf4ef851d9545de3506e3a8554b444b695",
    "D": "e1746ad27730493fb649b79f7be144b002b1f54e",
    "Q": "5c18a0793af1f919de1056f536c01a0af4b00fd8",
    "Y": "6a314d49a5c81f3a3a8ad822ea3c6409e6cd95b7",
    "M": "6ef8fa3e9872a5a16b92b5d218b2c5583565fb16",
}


def para(text, size=10.5, color=INK, bold=False):
    return Paragraph(
        text,
        ParagraphStyle(
            "body",
            fontName="Helvetica-Bold" if bold else "Helvetica",
            fontSize=size,
            leading=size * 1.38,
            textColor=HexColor(color),
        ),
    )


class Report:
    def __init__(self, name, title):
        self.c = Canvas(str(OUT / (name + ".pdf")), pagesize=A4, invariant=1)
        self.c.setAuthor("SmartCampus team")
        self.c.setTitle(title)
        self.num, self.title = name[:2], title

    def start(self, title, lead):
        c = self.c
        c.setFillColor(HexColor(TEAL))
        c.setFont("Helvetica-Bold", 9)
        c.drawString(
            X,
            H - 42,
            "SMARTCAMPUS     /     IT PROJECT MANAGEMENT     /     " + self.num,
        )
        c.drawRightString(W - X, H - 42, "14 DEC 2026     /     REVIEW DRAFT")
        c.setStrokeColor(HexColor("#BDCED7"))
        c.line(X, H - 52, W - X, H - 52)
        c.line(X, 47, W - X, 47)
        c.setFont("Helvetica", 8.5)
        c.setFillColor(HexColor(GREY))
        c.drawString(X, 30, "SmartCampus   /   " + self.title)
        c.drawRightString(
            W - X, 30, "Independent review pending     /     " + str(c.getPageNumber())
        )
        self.y = H - 67
        self.put(para(title, 23, NAVY, True), 7)
        self.put(para(lead, 12, TEAL), 12)

    def put(self, obj, gap=9):
        _, h = obj.wrap(BODY, H)
        self.y -= h
        if self.y < 54:
            raise ValueError((self.title, self.c.getPageNumber(), self.y))
        obj.drawOn(self.c, X, self.y)
        self.y -= gap

    def head(self, title):
        self.y -= 4
        self.put(para(title, 13, NAVY, True), 5)

    def body(self, text):
        self.put(para(text))

    def table(self, widths, rows):
        data = [
            [
                para(cell, 9.5, "#FFFFFF" if i == 0 else INK, i == 0 or j == 0)
                for j, cell in enumerate(row)
            ]
            for i, row in enumerate(rows)
        ]
        t = Table(data, colWidths=[BODY * w / 100 for w in widths])
        t.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), HexColor(NAVY)),
                    (
                        "ROWBACKGROUNDS",
                        (0, 1),
                        (-1, -1),
                        [HexColor("#EDF4F7"), HexColor("#F8FAFC")],
                    ),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 7),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ]
            )
        )
        self.put(t, 12)

    def finish(self, links, last=True):
        items = []
        for label, key, path in links:
            sha = PINS[key]
            url = f"https://github.com/yerassyl-clou/SmartCampus/blob/{sha}/docs/final-exam/{path}"
            items.append(f'<link href="{url}"><u>{label} ({sha[:7]})</u></link>')
        self.put(para("Sources    " + "   /   ".join(items), 8.5, GREY), 0)
        self.c.showPage()
        if last:
            self.c.save()


CASE = ("Business case", "G", "business/BUSINESS_CASE.md")
PLAY = ("Delivery playbook", "M", "AGENT_PLAYBOOK.md")
BOARD = ("Sprint snapshot", "B", "evidence/FINAL-13/board-2026-12-14.json")
RELEASE = ("Release decision", "P", "product/RELEASE_MANIFEST.md")
COST = ("Cost evidence", "Y", "management/CONTRIBUTION_AND_COST_EVIDENCE.md")
PLAN = ("Resource plan", "G", "finance/RESOURCE_PLAN.md")


def business():
    r = Report("01-business-case", "Business Case")
    r.start(
        "Business case",
        "Can a student verify a deadline without searching the entire syllabus? The team can test that question now with the offline prototype.",
    )
    r.head("The student problem")
    r.body(
        "A student preparing a research brief may see a date in a chat, instructions in a PDF and a reminder on a separate calendar. A copied date can lose the conditions attached to it. Our first audience is KBTU students who need to check course requirements on a phone or laptop."
    )
    r.head("A concrete decision in Design Research")
    r.body(
        "In the fictional course, the brief is due on November 30. The prepared answer links to section 3, where the student can verify both the date and the requirement to include a research question and two interview prompts. The example demonstrates traceability. It provides no evidence of time saved or live AI accuracy."
    )
    r.table(
        [25, 39, 36],
        [
            ["Option", "What students gain", "Trade-off"],
            [
                "Search the PDF",
                "Direct access to the original wording.",
                "Students must locate each rule and track dates elsewhere.",
            ],
            [
                "Use a calendar",
                "A quick view of upcoming work.",
                "Manual entries can omit the source or become outdated.",
            ],
            [
                "Use SmartCampus",
                "A question, a linked excerpt and a deadline in one course view.",
                "The exam build uses authored examples. Private uploads and live answers still need qualification.",
            ],
        ],
    )
    r.head("What would justify further investment?")
    r.body(
        "Ask consenting students to find a due date and its two requirements with each method. Record correct answers, successful source checks and elapsed time. Alternate the order to reduce practice effects. Compare completion rates and median times before claiming a benefit."
    )
    r.body(
        "A department could sponsor a future deployment if the trial demonstrates value and the team can protect private material. No customer commitment, measured demand or revenue has been established. File 08 tests how the historical forecast changes with adoption."
    )
    r.head("Recommendation")
    r.body(
        "Use file 05 for the exam under the USD 0 operating cap. Defer a public launch until independent testing confirms access isolation, recovery and the selected release mode. Gleb’s business assumptions remain under review."
    )
    r.finish([CASE, PLAY, RELEASE])


def roadmap():
    r = Report("03-product-roadmap", "Product Roadmap")
    r.start(
        "Product roadmap",
        "The goal is to help students return to the same course, check a cited answer and act on a verified deadline. The current release decision is HOLD.",
    )
    r.head("Six stages and the evidence needed to advance")
    r.table(
        [26, 37, 37],
        [
            ["Stage and owner", "Evidence by 14 December", "Next decision"],
            [
                "1   Baseline<br/>Danaya and Ratislav",
                "The merged guest shell supports an offline course, replay and citation. File 05 runs locally.",
                "Preserve a known working copy for the defense. Keep the example labeled.",
            ],
            [
                "2   Ownership<br/>Gleb and Yerassyl",
                "Local checks found recursive profile access and excessive grants. Hosted migration is held.",
                "Review the corrected migration order, protected fields and two-owner isolation.",
            ],
            [
                "3   Ingestion<br/>Gleb and Ratislav",
                "Local upload-resume evidence exists. The combined service walkthrough keeps upload disabled.",
                "Verify private storage, the 10,000,000-byte limit, parsing, duplicates and deletion.",
            ],
            [
                "4   Retrieval<br/>Gleb and Ratislav",
                "A local fixture returns an excerpt. Live inference, usage accounting and cleanup remain open.",
                "Test owned retrieval, quota reservations and failure recovery on the accepted service.",
            ],
            [
                "5   Integration<br/>Danaya and Yerassyl",
                "The 11 December protected preview is demo-only. The newer local composition exercises courses, dates and chat.",
                "Ratislav qualifies the exact hosted candidate after session, source and restore checks.",
            ],
            [
                "6   Evidence<br/>All four owners",
                "The team has a local prototype and a draft defense. Actual effort and pilot outcomes remain unknown.",
                "Review each file and its sources, rehearse, then verify access and individual submission.",
            ],
        ],
    )
    r.head("How the team prioritized scope")
    r.body(
        "The Must stories cover guest access, identity, courses, materials, cited chat, deadlines, data control, accessibility and measurement. The playbook assigns chat to US05 and data control to US07. Gleb’s draft labels US07 as chat. Reconcile this before accepting file 02."
    )
    r.body(
        "Cross-course search follows single-course isolation. General answers remain optional. OCR, Teams synchronization and paid expansion stay outside the sprint. These choices limit new dependencies while the team verifies the core path."
    )
    r.finish(
        [
            ("Roadmap", "G", "planning/ROADMAP.md"),
            PLAY,
            ("Local QA", "Q", "quality/UX_INTEGRATION_QA.md"),
            RELEASE,
        ],
        False,
    )
    r.start(
        "From sprint work to submission",
        "The team can finish the exam package while public launch remains on hold. Dates use Asia/Almaty.",
    )
    r.head("Sprint goal and workload")
    r.body(
        "Produce one reproducible candidate for independent qualification and a working offline demonstration. At 13:46 on 14 December, the final sprint had 3 tasks Done, 14 In Progress, 4 To Do and none in Review. File 04 lists all 21 tasks."
    )
    r.table(
        [24, 44, 32],
        [
            ["Owner", "Planned work", "Hours and range"],
            ["Gleb", "Data controls, ingestion and financial evidence", "33  (26–44)"],
            ["Ratislav", "API, qualification and video backup", "30  (22–38)"],
            ["Danaya", "Interface, backlog and retrospective", "23  (17–29)"],
            ["Yerassyl", "Integration, release and analytics", "22  (17–29)"],
            ["Shared once", "Presentation, review and defense", "6  (5–8)"],
        ],
    )
    r.body(
        "The 8 December estimates add to 114 hours, with a range of 87–148. They include review and rework. The team has no verified update on hours already spent or remaining capacity."
    )
    r.head("Milestones and fallback decisions")
    r.table(
        [28, 72],
        [
            ["Date", "Team action"],
            [
                "14 Dec · observed",
                "The 12:15 release deadline passed without an accepted hosted build. Retain the offline prototype and keep public enrollment closed.",
            ],
            [
                "18 Dec · proposed",
                "Refresh the board and estimates. At 20:00, rehearse the seven-minute presentation and five-minute demo with questions if all four confirm.",
            ],
            [
                "19 Dec · planned",
                "Inspect all ten files, links, checksums, photos and contribution statements. Test the prototype and backup on the defense computer.",
            ],
            [
                "20 Dec · due",
                "Each participant uploads the same ten files to Teams before the exam. The exact cutoff time and defense order remain unknown.",
            ],
            [
                "Through 27 Dec",
                "Recruit only after Workspace GO. Record later observations separately from the evidence frozen for submission.",
            ],
        ],
    )
    r.finish([BOARD, ("Pilot windows", "A", "pilot/METRICS_RUNBOOK.md"), RELEASE])


def finance():
    r = Report(
        "08-financial-and-resource-management-report",
        "Financial and Resource Management Report",
    )
    r.start(
        "Budget and profit forecast",
        "The operating cap for the academic project is USD 0. The historical commercial model below is a scenario for evaluating feasibility.",
    )
    r.head("What the historical scenario assumes")
    r.body(
        "One department-month means one department using the service for one month. The model assumes USD 200 in revenue and USD 30 in variable cost per unit. Annual fixed costs are 12 × USD 160, plus USD 800 at startup."
    )
    r.table(
        [37, 37, 26],
        [
            ["Base case", "Calculation", "USD"],
            ["Projected revenue", "28 × 200", "5,600"],
            ["Variable cost", "28 × 30", "840"],
            ["Fixed cost", "12 × 160", "1,920"],
            ["Startup cost", "One initial outlay", "800"],
            ["Projected net result", "5,600 - 840 - 1,920 - 800", "2,040"],
        ],
    )
    r.head("How sensitive is the result to demand?")
    rows = [["Department-months", "Revenue", "Total costs", "Net result"]]
    for units in (12, 14, 16, 28):
        costs = 2720 + 30 * units
        rows.append(
            [str(units), f"{200 * units:,}", f"{costs:,}", f"{200 * units - costs:,}"]
        )
    r.table([34, 22, 22, 22], rows)
    r.body(
        "Each department-month contributes USD 170 toward USD 2,720 in fixed and startup costs. Break-even requires 16 department-months. This volume threshold does not identify a calendar month. The stated month 10 break-even needs a dated cash-flow schedule."
    )
    r.head("Source discrepancy for owner review")
    r.body(
        "FORECAST.csv repeats the full 28-unit scenario in M1 and M2. Summing both would double-count the business case. This report uses the scenario once. Gleb should supply the monthly distribution and confirm whether labor is included before the team relies on the forecast."
    )
    r.finish([CASE, ("Forecast CSV", "G", "finance/FORECAST.csv"), PLAN], False)
    r.start(
        "Resources and spending evidence",
        "The team can demonstrate the prototype offline without provisioning new services. Total spending and the cost of human work remain unknown.",
    )
    r.head("Resource allocation")
    r.body(
        "The 8 December plan assigns Gleb 33 hours for data and planning, Ratislav 30 for API and QA, Danaya 23 for frontend and evidence, and Yerassyl 22 for integration and release. Six shared hours bring the plan to 114. File 03 shows the ranges. Actual minutes and labor rates remain unverified."
    )
    r.table(
        [26, 42, 32],
        [
            ["Resource", "Observed evidence", "Financial treatment"],
            [
                "Vercel",
                "The team billing request for 25 Nov to 14 Dec UTC, end exclusive, returned costs_not_found.",
                "Unknown. Obtain a scoped statement before computing budget variance.",
            ],
            [
                "Supabase",
                "The preview used the Free plan. Historical storage and billing totals were unavailable.",
                "Unknown. Reconcile database, storage and transfer once per project.",
            ],
            [
                "Codex and model provider",
                "Danaya recorded AI-assisted development, testing and drafting. Local chat tests used synthetic responses.",
                "Unknown. Separate development tools from application inference.",
            ],
            [
                "Team labor",
                "GitHub records support work on 21 tasks. Danaya supplied a dated addendum for files 02, 08, 09 and 10.",
                "Unknown. Do not convert commits, estimates or agent runtime into human hours.",
            ],
        ],
    )
    r.head("Spending controls and decision")
    r.body(
        "Keep paid upgrades disabled. Check the available provider allowance before enabling hosted work. The playbook calls for a Vercel warning at 70% and stopping new ingest or dynamic demo traffic before 85%. Use the local replay when headroom is uncertain."
    )
    r.body(
        "A zero-dollar cap alone cannot establish savings or a favorable variance. Obtain redacted, period-specific provider records and supported labor entries. Count shared charges once. Until then the team can justify the offline demonstration, but cannot establish commercial profitability or a verified zero-cost deployment."
    )
    r.finish(
        [
            COST,
            ("Danaya’s record", "D", "contributions/DANAYA-2026-12-14.md"),
            ("Actuals", "G", "finance/ACTUALS.md"),
            PLAY,
        ]
    )


if __name__ == "__main__":
    PINS["A"] = "a4fe26230c3f59eb1560828bfc44439b8a770a8f"
    business()
    roadmap()
    finance()
