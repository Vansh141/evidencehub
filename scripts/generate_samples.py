"""Generate the binary sample documents (PDF and DOCX) in `samples/`.

The Markdown, HTML and TXT samples are plain files in the repo. This script exists so the
binary samples are reproducible and reviewable as code:

    python scripts/generate_samples.py
"""

from __future__ import annotations

from pathlib import Path

SAMPLES = Path(__file__).resolve().parents[1] / "samples"

# Each inner list is one PDF page: (heading, [paragraphs]).
HANDBOOK_PAGES: list[list[tuple[str, list[str]]]] = [
    [
        (
            "1. Welcome to Brightpath",
            [
                "This handbook describes the policies and benefits that apply to all full-time "
                "employees of Brightpath Software Inc. Where a dedicated policy exists, such as the "
                "IT Access Policy or the Expense and Travel Policy, that policy contains the details.",
                "Questions about this handbook should be sent to the People Operations team in the "
                "#ask-people Slack channel.",
            ],
        ),
        (
            "2. Working Hours",
            [
                "Brightpath uses flexible working hours. Core collaboration hours are 10:00 to 16:00 "
                "in your local time zone, Monday to Friday. Outside core hours, employees may "
                "organize their schedule freely.",
                "Full-time employees work 40 hours per week. Overtime for non-exempt employees must be "
                "approved in advance by a manager.",
            ],
        ),
    ],
    [
        (
            "3. Paid Time Off",
            [
                "Full-time employees receive 25 days of paid time off (PTO) per calendar year. PTO "
                "accrues monthly at 2.08 days per month, starting on the first day of employment.",
                "Up to 5 unused PTO days can be carried over into the next calendar year. Carried-over "
                "days expire if they are not used by March 31.",
                "Requests for more than 3 consecutive days of PTO must be submitted in Workday at "
                "least 2 weeks in advance and approved by your manager.",
            ],
        ),
        (
            "4. Company Holidays",
            [
                "Brightpath observes 10 paid company holidays per year. The holiday calendar for each "
                "country is published in Workday every December for the following year.",
            ],
        ),
    ],
    [
        (
            "5. Sick Leave",
            [
                "Employees receive 10 days of paid sick leave per calendar year, separate from PTO. "
                "Sick leave does not carry over.",
                "A doctor's note is required for absences longer than 3 consecutive working days. "
                "Notify your manager as early as possible on the first day of absence.",
            ],
        ),
        (
            "6. Parental Leave",
            [
                "Primary caregivers receive 16 weeks of fully paid parental leave. Secondary caregivers "
                "receive 6 weeks of fully paid parental leave.",
                "Employees become eligible for parental leave after 6 months of continuous employment. "
                "Leave must be taken within 12 months of the birth or adoption.",
            ],
        ),
    ],
    [
        (
            "7. Remote Work",
            [
                "Employees may work remotely up to 3 days per week with their manager's approval. "
                "Fully remote arrangements require approval from the VP of the employee's department.",
                "Employees approved for remote or hybrid work receive a one-time home office stipend "
                "of $500 for equipment. Internet costs are reimbursed up to $50 per month.",
                "Working from a country other than your country of employment is limited to 30 days "
                "per calendar year and requires prior approval from People Operations.",
            ],
        ),
    ],
    [
        (
            "8. Code of Conduct",
            [
                "Employees must not accept gifts or hospitality worth more than $100 from vendors, "
                "customers, or partners. Gifts above this value must be politely declined or reported "
                "to the Legal team.",
                "Concerns about misconduct can be reported to your manager, People Operations, or "
                "anonymously through the ethics hotline. Retaliation against anyone who reports a "
                "concern in good faith is prohibited.",
            ],
        ),
        (
            "9. Performance Reviews",
            [
                "Performance reviews take place twice a year, in June and December. Reviews include a "
                "self-assessment, peer feedback, and a conversation with your manager.",
                "Compensation changes are decided once per year during the December review cycle.",
            ],
        ),
    ],
]

IT_POLICY: list[tuple[int, str, list[str]]] = [
    (
        1,
        "Purpose and Scope",
        [
            "This policy defines how Brightpath employees and contractors get, use, and lose access "
            "to company systems and data. It applies to every account, device, and system that "
            "stores or processes Brightpath data.",
        ],
    ),
    (1, "Account Security", []),
    (
        2,
        "Passwords",
        [
            "Passwords must be at least 14 characters long. Passphrases made of several random words "
            "are encouraged.",
            "Passwords must not reuse any of your last 10 passwords. Passwords are not rotated on a "
            "fixed schedule; they must be changed immediately if a compromise is suspected.",
            "All employees must store work passwords in 1Password, the company password manager.",
        ],
    ),
    (
        2,
        "Multi-Factor Authentication",
        [
            "Multi-factor authentication (MFA) is required on every company system that supports it. "
            "Approved methods are an authenticator app or a hardware security key.",
            "SMS and voice-call codes are not allowed as MFA methods.",
            "Administrators and anyone with production access must use a hardware security key "
            "(YubiKey) issued by IT.",
        ],
    ),
    (
        1,
        "Access Requests",
        [
            "Request access through the Access Request form in ServiceDesk. Each request must be "
            "approved by your manager and by the system owner.",
            "Standard access requests are fulfilled within 2 business days of approval.",
            "Production access is granted just in time: it is approved per task and expires "
            "automatically after 8 hours.",
        ],
    ),
    (
        1,
        "Access Reviews",
        [
            "System owners review all user access every quarter and remove access that is no longer "
            "needed. Admin access is reviewed monthly.",
        ],
    ),
    (
        1,
        "Offboarding",
        [
            "When an employee or contractor leaves, all of their accounts must be disabled within 4 "
            "hours of the termination notice from People Operations.",
            "Company laptops and security keys must be returned within 5 business days of the last "
            "working day.",
        ],
    ),
    (
        1,
        "Devices",
        [
            "Company laptops must use full disk encryption and lock the screen after 5 minutes of "
            "inactivity. Operating system security updates must be installed within 14 days of "
            "release.",
            "Personal devices may only access company email and chat, and only after enrollment in "
            "mobile device management (MDM).",
            "Report a lost or stolen device to the IT Service Desk within 1 hour so it can be wiped "
            "remotely.",
        ],
    ),
]

CLASSIFICATION_TABLE = [
    ("Classification", "Examples", "Handling"),
    ("Public", "Marketing site, published docs", "No restrictions"),
    ("Internal", "Handbook, org charts, roadmaps", "Employees and contractors only"),
    (
        "Confidential",
        "Customer contracts, financials",
        "Need-to-know, encrypted at rest",
    ),
    (
        "Restricted",
        "Customer personal data, secrets",
        "Named individuals, logged access",
    ),
]


def build_pdf(path: Path) -> None:
    from fpdf import FPDF

    pdf = FPDF(format="Letter")
    pdf.set_title("Brightpath Employee Handbook")
    pdf.set_author("Brightpath People Operations")
    pdf.set_margins(22, 22, 22)
    for page_number, sections in enumerate(HANDBOOK_PAGES, start=1):
        pdf.add_page()
        pdf.set_font("Helvetica", "I", 9)
        pdf.cell(
            0,
            6,
            "Brightpath Employee Handbook - 2025 Edition",
            new_x="LMARGIN",
            new_y="NEXT",
        )
        pdf.ln(4)
        if page_number == 1:
            pdf.set_font("Helvetica", "B", 20)
            pdf.cell(0, 12, "Employee Handbook", new_x="LMARGIN", new_y="NEXT")
            pdf.ln(4)
        for heading, paragraphs in sections:
            pdf.set_font("Helvetica", "B", 14)
            pdf.cell(0, 9, heading, new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)
            pdf.set_font("Helvetica", "", 11)
            for para in paragraphs:
                pdf.multi_cell(0, 6, para, new_x="LMARGIN", new_y="NEXT")
                pdf.ln(3)
            pdf.ln(3)
    pdf.output(str(path))


def build_docx(path: Path) -> None:
    import docx

    document = docx.Document()
    document.core_properties.title = "IT Access Policy"
    document.add_heading("IT Access Policy", level=0)
    document.add_paragraph("Version 4.0. Owner: Security & IT. Review cycle: annual.")
    for level, heading, paragraphs in IT_POLICY:
        document.add_heading(heading, level=level)
        for para in paragraphs:
            document.add_paragraph(para)
    document.add_heading("Data Classification", level=1)
    document.add_paragraph("All company data belongs to one of four classification levels:")
    table = document.add_table(rows=0, cols=3)
    for row in CLASSIFICATION_TABLE:
        cells = table.add_row().cells
        for cell, value in zip(cells, row, strict=True):
            cell.text = value
    document.save(str(path))


def main() -> None:
    SAMPLES.mkdir(exist_ok=True)
    build_pdf(SAMPLES / "employee-handbook.pdf")
    build_docx(SAMPLES / "it-access-policy.docx")
    print(f"Wrote {SAMPLES / 'employee-handbook.pdf'} and {SAMPLES / 'it-access-policy.docx'}")


if __name__ == "__main__":
    main()
