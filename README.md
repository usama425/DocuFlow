<div align="center">

<img src="docu_flow/public/images/docuflow-logo.svg" width="72" alt="DocuFlow logo">

# DocuFlow

**Document management and e-signatures on Frappe**

Folder Permissions · Versions with Check-out · Approval Routes · Password-confirmed Sign-off · Read & Understood · Periodic Reviews · Retention & Legal Hold · Secure Share Links · E-signature Envelopes · Stamped PDFs · Tamper-evident Audit Certificate

![Frappe](https://img.shields.io/badge/Frappe-v14%20%7C%20v15%20%7C%20v16-0089FF?logo=frappe&logoColor=white)
![ERPNext](https://img.shields.io/badge/ERPNext-optional-2F9E44)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-yellow)

</div>

---

DocuFlow keeps controlled documents in one library: policies, procedures, forms, contracts and records. Each folder has its own access rules, which pass down to the folders inside it. Every upload becomes a new version with a SHA-256 fingerprint, and a version's file can never be changed afterwards.

A new version goes through an approval route before it is published. Approvers can be asked to confirm their decision with their password, which makes it an electronic signature. Once a version is published, the people who must read it are asked to confirm they did. The owner is reminded when a review is due, and retention rules decide when old documents may be destroyed.

DocuFlow also sends PDFs out for signature. Signers draw or type their signature on a web page and can be asked for a code sent by email. When the last person signs, they all receive a stamped PDF with a Certificate of Completion. Every step is recorded in an audit trail where each entry is chained to the one before it with a hash.

It runs on plain Frappe. With ERPNext installed, quotations, sales and purchase orders and contracts get a **Send for Signature** button and show their signature status. Signed contracts are marked as signed.

## Table of contents

- [Features](#features)
- [How a document flows](#how-a-document-flows)
- [How a signature request flows](#how-a-signature-request-flows)
- [Modules and DocTypes](#modules-and-doctypes)
- [Installation](#installation)
- [Getting started](#getting-started)
- [Access control](#access-control)
- [Approvals and electronic signatures](#approvals-and-electronic-signatures)
- [Signing documents](#signing-documents)
- [The signed PDF and its certificate](#the-signed-pdf-and-its-certificate)
- [Share links](#share-links)
- [Reviews, retention and legal hold](#reviews-retention-and-legal-hold)
- [Roles](#roles)
- [Reports and pages](#reports-and-pages)
- [Automation](#automation)
- [Running tests](#running-tests)
- [Project structure](#project-structure)
- [Technical highlights](#technical-highlights)
- [Roadmap](#roadmap)
- [License](#license)

## Features

### Library
- **Folders** arranged as a tree. Access rules are set per user, role or everyone, at three levels: Read, Write or Manage. Rules pass down to subfolders, and a folder can stop inheriting them.
- **Documents** are numbered by type (`SOP-0001`, `POL-0003`) and have an owner, a confidentiality level, keywords and **index fields** defined per document type, such as Supplier, Contract Value or Expiry Date. Index fields are checked by type: dates, numbers and choices from a list.
- **Versions are immutable.** Each upload gets a label (1.0, then 1.1 for a minor change or 2.0 for a major one), a SHA-256 fingerprint, its size and page count. A version's file cannot be replaced. Files whose content doesn't match their extension, such as an `.exe` renamed to `.pdf`, are refused.
- **Check-out and check-in.** Checking out a document locks it while you edit. Uploading the new version checks it back in.
- **Full-text search** finds words inside the files as well as their titles and index fields. Text is read from PDF, DOCX, XLSX, PPTX and OpenDocument files without extra libraries. Matches in the number or title rank above matches in the body, and every search term must appear.
- **Library page** with breadcrumbs, folder tiles, drag-and-drop upload and search scoped to the current folder.
- **Access log** of every view, download, check-out, share-link download and signing download.
- **Watermarked downloads**, optional: PDFs downloaded from the desk carry the reader's name and the time.

### Control
- **Approval routes** run their steps in order. Each step's approvers are named users, a role, the document owner or the nearest folder owner, and they decide in parallel. A step needs any one approval, all of them, or a minimum number.
- **Electronic signatures on approvals.** A step can require the approver's password and record what the signature means: Reviewed, Approved, Authored or Verified.
- **Delegation**: approvers can hand their approvals to a colleague while they are away, and the hand-over can be passed on again.
- **Due dates** count working days. Approvers are reminded, and an overdue step is escalated to a named person.
- **Self-approval is blocked**: the author never approves their own version. If the author is the only approver in a step, the DocuFlow Managers decide instead.
- **Effective dates**: an approved version can be scheduled to take effect later.
- **Read and understood**: when a version is published, the roles listed on its document type are asked to confirm they read it, with due dates and reminders.
- **Periodic reviews** by document type. A review can end with "no changes needed", which restarts the clock, or with a new version.
- **Retention policies** start counting from creation, publication, obsolescence or the last change. When retention ends, the document is listed for review, archived or disposed of. Disposal deletes the files and keeps the record.
- **Legal hold** blocks archiving, disposal and deletion.
- **Document Control Sheet** print format: index fields, revision history with fingerprints, approvals with their e-signatures, and read confirmations.

### Signatures
- **Signature requests** can be made from any PDF version in the library, or from any record's print format: a quotation, a purchase order, a contract or an offer letter.
- **Signing order**: signers with the same number sign at the same time, and the next number starts when they are all done. Approvers and witnesses sign too, and CC recipients get the finished copy.
- **Signing page**: draw on a pad (mouse, touch or pen) or type your name, agree to sign electronically, then sign. Signers can also decline with a reason.
- **Second factor**: a six-digit code sent by email, valid for 10 minutes, with up to 5 tries.
- **Signature fields** placed on chosen pages: signature, initials, full name or date signed. Positions are presets or exact percentages. Rotated pages are handled.
- **Reminders and expiry**: each reminder sends a new link and the old one stops working.
- **Signed copies are filed** as a new version of the library document, or attached back to the record they came from.
- **Public verification page**: enter the code from the certificate and choose a PDF. The page compares the file's fingerprint, computed in the browser, with the signed copy and the original. The file is never uploaded.

## How a document flows

```
Upload ──► Draft v1.0 ──► Submit for Approval ──► Step 1: folder owner reviews
                                                     │ (Any / All / Minimum)
                                                     ▼
                                                  Step 2: manager approves with password
                                                     │
                     Request Changes / Reject ◄──────┤
                     (back to Draft)                 ▼
                                                  Published ──► readers confirm
                                                     │          review date set
            Check out ──► v1.1 ──► approval ─────────┘          previous version superseded
                                                     │
                                         Obsolete ──► Archived ──► (retention ends) ──► Disposed
                                                (legal hold blocks both)
```

## How a signature request flows

```
Draft (PDF + signers + fields)
   │ Send: PDF locked and fingerprinted, verification code issued
   ▼
Order 1 signers get links ──► view ──► (email code) ──► consent ──► sign / decline
   │ all of order 1 signed
   ▼
Order 2 signers get links ──► ...
   │ last signature
   ▼
Completed: fields stamped on the pages, certificate appended,
           signed copy filed, everyone (and CC) emailed the PDF
```

## Modules and DocTypes

| Module | DocTypes |
|---|---|
| **DocuFlow Setup** | DocuFlow Settings, DMS Document Type (+ Field, Reader), DMS Retention Policy, DMS Delegation, DMS Signable DocType |
| **DocuFlow Library** | DMS Folder (+ Access), DMS Document (+ Metadata, Reference), DMS Document Version, DMS Share Link, DMS Access Log, DMS Acknowledgement |
| **DocuFlow Approvals** | DMS Approval Route (+ Step), DMS Approval Request (+ Step, Action) |
| **DocuFlow Signatures** | DMS Signature Request (+ Signer, Field), DMS Signature Event, DMS Saved Signature |

There are 26 DocTypes, all prefixed "DMS" or "DocuFlow", so they don't clash with Frappe's File or ERPNext's Contract.

## Installation

Use the branch that matches your bench:

| Branch | Frappe | Python |
|---|---|---|
| [`version-16`](https://github.com/usama425/DocuFlow/tree/version-16) | v16 | 3.14 |
| [`version-15`](https://github.com/usama425/DocuFlow/tree/version-15) | v15 | 3.10 or newer |
| [`version-14`](https://github.com/usama425/DocuFlow/tree/version-14) | v14 | 3.10 or newer |

```bash
cd ~/frappe-bench
bench get-app https://github.com/usama425/DocuFlow --branch version-16   # or version-15 / version-14

bench --site your-site.local install-app docu_flow
bench --site your-site.local migrate
```

On install, DocuFlow adds:
- **Roles**: DocuFlow Manager, DocuFlow User and DocuFlow Auditor.
- **A top folder**, *All Documents*. DocuFlow Users can write in it.
- **Retention policies**: *Seven Years after Obsolete* (review) and *Five Years after Creation* (archive).
- **An approval route**, *Owner then Quality*. The folder owner reviews first, then a DocuFlow Manager approves with their password.
- **Document types**: Policy, Procedure (every DocuFlow User must read it), Work Instruction, Form, Contract and Record.
- **With ERPNext**: *Signature Status* fields on Quotation, Sales Order, Purchase Order and Contract, and a Send for Signature button on those forms.

PDF stamping uses `pypdf`, which Frappe already depends on (Frappe v14 ships `PyPDF2`; both work). Printing a record for signature uses wkhtmltopdf, as Frappe's own PDFs do. There are no other dependencies.

## Getting started

1. Open **DocuFlow Settings** and check the allowed file types, the signature expiry and the consent text. On a test site, click **Load Demo Data** to see everything working.
2. Build your folders in the **Library** or the **Folder Tree**. Give each folder an owner and access rules.
3. Adjust the **Document Types**: the abbreviation used in numbers, the approval route, the review cycle, the retention policy, the roles that must read, and the index fields.
4. Drag files onto the Library page. Each file becomes a document at version 1.0.
5. Click **Submit for Approval** on a document. Approvers find the request in **My Inbox**, by email and as a ToDo.
6. To collect signatures, open a PDF document and choose **Share → Send for Signature**. Add signers and, if you want, where they should sign, then click **Send**.

## Access control

| Who | Access |
|---|---|
| DocuFlow Manager, System Manager | Manage everything |
| DocuFlow Auditor | Read everything, change nothing, see the access log |
| Folder owner | Manage the folder and everything below it |
| Folder rules | Read, Write or Manage for a user, a role or everyone, inherited by subfolders unless a folder stops inheriting |
| Document owner | Manage their own documents |
| Approvers, internal signers, required readers | Read the document while their task is open |

**Restricted** documents are hidden from people who only have Read access to the folder. The same rules apply to desk lists, forms, the library page, search and reports, through `permission_query_conditions` and `has_permission` hooks.

## Approvals and electronic signatures

A request copies its route's steps when it starts and resolves each step to people:
- **User** or **Role**: the named user, or every enabled user with the role.
- **Document Owner**: the person accountable for the document.
- **Folder Owner**: the owner of the nearest folder up the tree that has one.

Active delegations are applied at that point. Approvers delegated to after a step has started can still decide, on behalf of the person who delegated.

When a step needs a password, the approver re-enters it, and the decision is stored with the meaning of the signature, the time and the IP address. A rejection or a request for changes needs a comment. When the last step approves, the version is published, or scheduled if it has an *Effective From* date. A request for changes sends the version back to draft.

## Signing documents

The person sending the request picks the PDF, adds signers with their order and role, places fields if they want, and clicks **Send**. From then on the PDF is fixed: its SHA-256 is recorded, and completion is refused if the stored file has changed.

Each signer receives a link with a 256-bit random token. Only a hash of the token is stored, so a copy of the database can't be used to sign. A link stops working when it is replaced by a reminder, when the request is withdrawn or expires, and once the signer has signed. If one-time codes are on, the code is stored as a salted hash keyed with the site's encryption key and allows 5 tries.

Colleagues who are signers can sign from **My Inbox** while logged in. The certificate then records "Logged-in user" as how they were verified, and they can save their signature for next time.

## The signed PDF and its certificate

When the last signer signs, DocuFlow:
1. Draws each placed field onto its page: signature strokes as vector paths, or a typed signature, with the signer's name and the time underneath.
2. Appends a **Certificate of Completion**:
   - the request, its verification code and the original file's SHA-256
   - for each signer: their signature, IP address, how they were verified and when they consented
   - the full audit trail
   - whether the hash chain is intact
3. Saves the result, records its SHA-256 and emails it to every signer and CC.

The overlays and the certificate are written by a small PDF writer in pure Python (`utils/pdfgen.py`) that uses the standard PDF fonts. pypdf merges them onto the pages, so no HTML-to-PDF step is involved.

**Audit chain.** Each event (Created, Sent, Viewed, Code Sent, Code Verified, Consented, Signed, Declined, Reminded, Voided, Expired, Completed) stores `hash = SHA-256(previous hash | event fields)`. If any stored event is edited or deleted, the chain breaks from that point on, and the request form, the certificate and the verification page all show it.

## Share links

**Share → Share Link** creates a link for someone outside the desk. You can set an expiry date (capped in settings), a password, a download limit, and a watermark with the recipient's email. The link is shown once, and only its hash is stored. The public page checks the password before the download, which is a POST request, so passwords never appear in URLs. Every download goes into the access log, and links can be withdrawn at any time.

## Reviews, retention and legal hold

- **Reviews**: the next review date is the effective date plus the type's review cycle. The owner is emailed when the review comes within the warning window and every week once it is overdue. **Mark as Reviewed** restarts the clock without a new version.
- **Retention**: when a document is made obsolete or archived, its disposal date is worked out from the type's retention policy. The daily job archives or lists documents whose retention has ended, and managers dispose of them with a reason. Disposal deletes the files and keeps the record and its history.
- **Legal hold**: only managers can set or lift it. It blocks archiving, disposal and deletion.

## Roles

| Role | Can |
|---|---|
| DocuFlow Manager | Everything, including folder setup, legal hold, disposal and the demo |
| DocuFlow User | Work in the folders they have access to: upload, check out, request approvals, send for signature, share |
| DocuFlow Auditor | Read every document, approval, signature and the access log |

## Reports and pages

| Report | Shows |
|---|---|
| DMS Document Register | Every document with type, folder, version, owner, confidentiality and dates |
| DMS Review Schedule | Reviews overdue and coming up, by owner |
| DMS Acknowledgement Status | Read confirmations by document or by person, with overdue counts |
| DMS Retention Schedule | Obsolete and archived documents with their disposal dates and holds |
| DMS Access Activity | Views, downloads, check-outs and share downloads (managers and auditors) |
| DMS Approval Turnaround | Hours from request to decision, per route, with escalations |
| DMS Signature Turnaround | Completion rate, median hours to complete and reminders per envelope |

**Pages**: the *Library* (folders, upload, search) and *My Inbox* (approvals, signatures, reading, reviews, check-outs, and your own requests and envelopes). The **DocuFlow** workspace has number cards for published documents, documents in review, overdue reviews, pending read confirmations, pending approvals and envelopes out, plus four charts.

## Automation

The daily job runs each task on its own, so one failure does not stop the rest:
- publish approved versions whose effective date has come
- remind approvers, and escalate overdue steps
- remind signers, and expire old requests
- remind people who haven't confirmed reading
- warn owners about reviews
- expire share links
- apply retention rules

## Running tests

```bash
# pure logic and the PDF writer: no site needed
bench --site your-site.local run-tests --module docu_flow.tests.test_calculations

# integration tests on a test site
bench --site test-site.local run-tests --module docu_flow.tests.test_docuflow
```

The 40 pure tests cover version labels, folder access, approval quorums, delegation chains, working-day due dates, signing order, one-time codes, verification codes with a check character, the audit hash chain, review and retention dates, search ranking, file sniffing, page rotation and field placement, signature stroke simplification, the PDF writer (cross-reference offsets, wrapping, overlays, certificate) and text extraction from Office files.

The integration tests cover:
- library: numbering and immutable versions, renamed files, check-out, folder and confidentiality access, search
- approvals: two-step approvals with passwords, wrong passwords, requests for changes, blocked self-approval, delegation, escalation
- sharing: share-link passwords and download limits
- signing: sequential signing with a certificate and verification, tampered audit trails, email codes, decline, withdraw and expiry
- life cycle: legal hold and disposal, protected version files

## Project structure

```
docu_flow/
├── docuflow_setup/          settings, document types, retention, delegation
├── docuflow_library/        folders, documents, versions, sharing, access log, acknowledgements,
│                            library + inbox pages, reports, workspace, print format
├── docuflow_approvals/      routes and requests
├── docuflow_signatures/     signature requests, audit events, saved signatures
├── utils/
│   ├── calculations.py      pure logic (unit tested)
│   ├── pdfgen.py            pure PDF writer: overlays, watermark, certificate
│   ├── textract.py          text from PDF and Office files
│   ├── access.py            folder rules and row-level permissions
│   ├── library.py           versions, check-out, publishing, life cycle, downloads
│   ├── approvals.py         routes in action, delegation, escalation
│   ├── signing.py           envelopes, links, codes, audit chain
│   ├── signed_pdf.py        stamping and the certificate
│   ├── sharing.py           share links
│   ├── acknowledgements.py  read and understood
│   ├── search.py            full-text search
│   ├── notify.py            emails
│   ├── erpnext.py           optional ERPNext fields and contract signing
│   └── demo.py              demo data through the real flows
├── www/                     sign, verify, shared
├── templates/emails/        email templates
├── api.py                   desk and website endpoints
└── tasks.py                 daily jobs
```

## Technical highlights

- **A PDF writer of its own**: about 500 lines of pure Python write the overlays and the certificate, with correct cross-reference tables, standard-font metrics for wrapping, vector signatures, rotated pages and a transparent watermark. It is tested without pypdf and checked against pypdf 7 and PyPDF2 2.1.
- **Secrets stored only as hashes**: signing links, share links and one-time codes. The codes are keyed with the site's encryption key, so even 6-digit codes can't be brute-forced from a copy of the database.
- **Tamper-evident audit**: a SHA-256 hash chain over every signing event, checked on the form, on the certificate and on the public verification page.
- **Fingerprinting in the browser**: the verification page hashes the PDF with Web Crypto and never uploads it.
- **Locking under concurrency**: parallel signers lock the request row before changing it, so two signatures at the same moment can't overwrite each other.
- **Access in one place**: folder rules, confidentiality and open tasks drive lists, forms, search, pages and reports alike.
- **Version-aware**: one code base for Frappe v14, v15 and v16. Only the pins and desk links differ per branch, and v16 adds the Dock.

## Roadmap

- [ ] In-browser PDF viewer with drag-to-place signature fields
- [ ] Reusable envelope templates (signer roles plus fields)
- [ ] OCR for scanned PDFs
- [ ] Bulk send: one document to many signers, each with their own envelope
- [ ] SMS one-time codes

## Contributing

Bug reports, ideas and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for the development setup, code style and how to run the tests, and use the [issue forms](https://github.com/usama425/DocuFlow/issues/new/choose) to report a bug or request a feature.

Security problems should be reported privately as described in [SECURITY.md](SECURITY.md).

## License

MIT. See [license.txt](license.txt).
