# 02 — NIST 800-53 / 800-171 / CMMC / FedRAMP

The US federal control stack. These four are one lineage: **SP 800-53** is the
master control catalog; **SP 800-171** is its tailored subset for protecting
Controlled Unclassified Information (CUI) on non-federal systems; **CMMC** is the
DoD program that *assesses* 800-171 implementation; **FedRAMP** applies 800-53
baselines to cloud services sold to the government. Learn the catalog once; the
rest are scopes and assessment wrappers over it.

## 0. Status and re-verification

> Statuses verified July 2026 against csrc.nist.gov, fedramp.gov, and the Federal
> Register. Re-verify dates before relying on them; route scoping/level decisions
> to your assessor or sponsor (engineering guidance, not assessment advice).

## 1. SP 800-53 — the control catalog

**Status:** **Rev 5**, finalized 10 Dec 2020 (Rev 5.1.1); the **SP 800-53/53B** catalog and baselines
reached **Release 5.2.0 on 27 Aug 2025** — NIST maintains Rev 5 through such
catalog releases; check csrc.nist.gov/pubs/sp/800/53/r5/upd1/final for a later
release or a Rev 6.

**20 control families**; Rev 5 added **PT** (PII processing) and **SR** (supply-
chain risk). The families engineers implement directly:

| Family | What it drives in code/infra |
|---|---|
| **AC** Access Control | RBAC/ABAC, least privilege, session control → [`sota-identity-access`](../../sota-identity-access/SKILL.md) |
| **AU** Audit & Accountability | auditable events, log content, retention, tamper-evidence → [`sota-observability`](../../sota-observability/SKILL.md), [`sota-detection-engineering`](../../sota-detection-engineering/SKILL.md) |
| **SC** System & Comms Protection | TLS, boundary/segmentation, FIPS crypto, key mgmt → [`sota-network-security`](../../sota-network-security/SKILL.md), [`sota-secrets-management`](../../sota-secrets-management/SKILL.md) |
| **SI** System & Info Integrity | flaw remediation, malware, input validation, monitoring → [`sota-code-security`](../../sota-code-security/SKILL.md) |
| **CM** Configuration Management | baselines, least functionality, change control → [`sota-devsecops`](../../sota-devsecops/SKILL.md), [`sota-kubernetes`](../../sota-kubernetes/SKILL.md) |
| **IA** Identification & Authentication | MFA, authenticator mgmt (800-63) → [`sota-identity-access`](../../sota-identity-access/SKILL.md) |
| **SA** System & Services Acquisition | secure SDLC, developer testing (SA-11/SA-15/SA-22) → [rules/03](03-ssdf-secure-sdlc.md) SSDF |
| **SR** Supply Chain Risk Management | software provenance and SBOM → [`sota-devsecops`](../../sota-devsecops/SKILL.md); hardware component provenance and anti-counterfeit (SR-4/SR-5/SR-11), disposal (SR-12) → [rules/05](05-iec-62443-ot-ics.md) §6 |

**Baselines (800-53B):** **low / moderate / high**, keyed to the system's impact
level (FIPS 199 categorization across confidentiality/integrity/availability),
plus a **privacy baseline** applied regardless of impact. Start from the baseline
and tailor ([rules/01](01-control-frameworks-as-code.md) §5) — never a blank catalog.

**Interchange format:** NIST publishes the catalog and baselines in **OSCAL**
(machine-readable JSON/XML/YAML). Consume OSCAL for the control catalog and emit
OSCAL SSP/SAP/SAR from your crosswalk ([rules/01](01-control-frameworks-as-code.md) §2) rather than hand-maintaining
Word documents.

## 2. SP 800-171 — protecting CUI on your systems

**Status:** **Rev 3 is FINAL — published 14 May 2024**
(csrc.nist.gov/pubs/sp/800/171/r3/final), superseding Rev 2. Re-derived from
800-53 Rev 5 moderate baseline; introduces **organization-defined parameters
(ODPs)** and reorganizes into **17 families** (Rev 2 had 14 — Rev 3 adds Planning,
System & Services Acquisition, and Supply Chain Risk Management).

> **Version caveat that bites right now:** CMMC Level 2 is currently pinned to
> **800-171 Rev 2** (110 controls) via the DoD rule text, even though NIST
> published Rev 3 in May 2024. Which revision your contract requires is a
> **contract-level fact** — verify against the DFARS clause / SSP template before
> building to Rev 3 numbering. Rev 3 also **renumbered** some requirements, so
> confirm exact IDs against the 800-171r3 PDF, not memory.

**What CUI is:** government-created or -owned information that is not classified but
requires safeguarding (contract data, technical drawings, etc.). If you process,
store, or transmit CUI on a non-federal system, 800-171 applies.

**The requirements that drive architecture** (Rev 2 numbering shown; map forward
carefully):
- **Define and isolate the CUI boundary** — boundary protection (3.13.1) and
  subnetworks for publicly accessible components (3.13.5). This is the single
  biggest design decision: a **CUI enclave** (segmented network/accounts/identity)
  keeps scope small; a flat network puts the whole company in scope.
- **FIPS-validated cryptography** to protect CUI confidentiality (3.13.11) — a
  *validated module* (FIPS 140-3, CMVP certificate), not merely "AES somewhere."
  See §4.
- **Audit logging & retention** (3.3.x) — auditable events, protected logs,
  reviewed.
- **Separation of duties + least privilege** (3.1.x) and **MFA** (3.5.3) for
  network/privileged access.
- **SPRS score:** DoD contractors self-assess against 800-171 and post a score to
  the Supplier Performance Risk System; the SSP + POA&M are the assessable
  artifacts. Generate them from the crosswalk ([rules/01](01-control-frameworks-as-code.md)), don't hand-write.

## 3. CMMC — assessing 800-171 for DoD

**Status:** the **CMMC program rule (32 CFR Part 170)** was published 15 Oct 2024
and became **effective 16 Dec 2024**. The **acquisition rule (48 CFR / DFARS, Case
2019-D041)** that lets DoD put CMMC clauses into contracts was published 10 Sep
2025, **effective 10 Nov 2025** (Federal Register 2024-22905 and 2025-17359). CMMC
is live; contract requirements are phasing in.

**Three levels:**
- **Level 1 (Foundational)** — Federal Contract Information (FCI); 15 requirements
  from FAR 52.204-21; **annual self-assessment**.
- **Level 2 (Advanced)** — CUI; **maps to NIST SP 800-171 (110 controls)**;
  self-assessment *or* third-party assessment by a **C3PAO** depending on the
  contract.
- **Level 3 (Expert)** — adds a subset of **SP 800-172** (enhanced controls for
  advanced persistent threats); government-led assessment.

**Phase-in** (per 32 CFR 170, clock from the 48 CFR effective date 10 Nov 2025):
Phase 1 (self-assessments) now → **Phase 2 (~Nov 2026)** L2 C3PAO certification in
solicitations → Phase 3 (~2027) L3 → Phase 4 (~2028) full inclusion. *Dates are
DoD-planned and can slip — verify against the actual DFARS clause at contract
time.* Engineering consequence: implement the 800-171 controls in §2, maintain an
SSP + POA&M as living, assessable evidence, and re-affirm annually.

## 4. FIPS-validated cryptography — the recurring hard requirement

CUI, FedRAMP, and many OT/federal contexts require **FIPS 140-3 validated
cryptographic modules** — not just "strong encryption." Engineering consequences:

- Use a crypto module holding a current **CMVP certificate** (check the module and
  version on the NIST CMVP list; "FIPS-capable" ≠ "validated" ≠ "operating in FIPS
  mode"). Verify the *module* your runtime actually loads. **FIPS 140-2
  validations stayed active until 21 Sep 2026 and every certificate moved to the CMVP
  Historical List on 22 Sep 2026**
  (csrc.nist.gov/projects/fips-140-3-transition-effort): a 140-2-only module is
  no longer *active* — a finding for new systems; for existing ones, record the
  agency's transition decision.
- In cloud: use the provider's **FIPS-validated endpoints/KMS** and record the
  module in the crosswalk ([`sota-secrets-management`](../../sota-secrets-management/SKILL.md)). A non-validated library
  (or a validated one running outside FIPS mode) protecting CUI is a **critical**
  finding.
- Don't roll your own or use a non-validated cipher for in-scope data. This is the
  one place "the crypto works fine" is not the standard — validation is the
  requirement.

## 5. FedRAMP — 800-53 for government cloud

**Status:** the traditional program uses **800-53 Rev 5 baselines** at **Low /
Moderate / High** impact (FIPS 199), via the **agency** or program (PMO) path. Since 4 May 2026
FedRAMP says **"Certification"**, not "Authorization", and names impact levels as
**Classes A–D** (fedramp.gov/changelog). **FedRAMP 20x** (fedramp.gov/20x) reframes
certification toward continuous, **machine-readable evidence** (Key Security
Indicators) over document-heavy SSPs: 20x Low pilot authorizations from **late July
2025**, Moderate (Phase 2) from **6 Mar 2026** (fedramp.gov/20x/timeline). The
**Consolidated Rules for 2026 (CR26)** apply from **4 Jul 2026** (incremental
adoption) and become **mandatory 1 Jan 2027**; FedRAMP Ready submissions ended
**28 Jul 2026**; 20x Class A applications open **3 Aug 2026**, Class B/C **31 Aug
2026**; new Rev 5 applications stop **11 Jun 2027** (fedramp.gov/2026/timeline,
read 2026-09-26). *Future-phase dates are FedRAMP plans — re-verify there.*

**Engineering implications (both paths):**
- **Authorization boundary:** a hard, documented edge around the service; every
  component and data flow that touches federal data is inside it and inventoried.
  Scope discipline is the whole game (as with the CUI enclave, §2).
- **Complete asset inventory**, reconciled continuously — a stale inventory is the
  most common ConMon finding.
- **Continuous monitoring (ConMon):** scanning, POA&M management, and change
  control run monthly, not at audit time.
- **20x-shaped work:** emit control evidence as **machine-readable KSIs** straight
  from the enforcing system ([rules/01](01-control-frameworks-as-code.md) §6) rather than transcribing into an SSP.
- **Customer Responsibility Matrix:** document which controls the consuming agency
  inherits from you vs. must implement themselves ([rules/01](01-control-frameworks-as-code.md) §3).

## 6. CNSA 2.0 — algorithms for US national security systems

**Scope first.** CNSA 2.0 binds US **National Security Systems** (NSS) and the commercial products
used in them, through CNSS Policy 15. It is not a FedRAMP, CUI or CMMC requirement; there, §4
applies. Outside NSS use [`sota-code-security` rules/24](../../sota-code-security/rules/24-post-quantum-migration.md), and adopt CNSA 2.0 only because a contract names it.
(Source for this section: NSA's CNSA 2.0 FAQ v2.2, October 2026, read 2026-12-21; re-verify before quoting.)

| Purpose | CNSA 2.0 | Interim (CNSA 1.0) |
|---|---|---|
| Encryption | AES-256 | AES-256 |
| Key establishment | ML-KEM-1024 | ECDH P-384, or DH/RSA ≥ 3072 |
| Signatures | ML-DSA-87 | ECDSA P-384, or RSA ≥ 3072 |
| Hash | SHA-384 or SHA-512 | SHA-384 |
| Firmware and software signing | ML-DSA-87, or LMS/XMSS (SP 800-208; LMS with SHA-256/192 recommended) | as signatures |

**Not allowed, though each is a NIST standard or a common default:** ML-KEM-768 and ML-DSA-65, so
also `X25519MLKEM768` and X-Wing; SLH-DSA for any use; HashML-DSA; the multi-tree HSS and XMSS^MT;
Ed25519, X25519 and P-256.

**Dates:** required in new NSS acquisitions by **1 Jan 2027**; equipment that cannot support it
phased out by **31 Dec 2030** unless excepted; mandatory by **31 Dec 2031** unless otherwise noted.
From 2027 no new NSS product should carry a burned-in root of trust that is not quantum-resistant.
Civilian agencies have a separate clock: per the same FAQ, Executive Order 14412 has directed
systems use post-quantum key establishment by the end of 2030 and signatures by the end of 2031.

**Engineering implications:**
- **"Hybrid" is not a synonym for compliant.** NSA does not require hybrids for security, and only a
  hybrid NSA itself identified counts. IKEv2 is the named case: a CNSA 1.0 exchange, then ML-KEM-1024.
- **TLS:** NSA's profile is an individual Internet-Draft (draft-becker-cnsa2-tls-profile-07, December
  2026), not an IETF standard. It allows TLS 1.3 with `TLS_AES_256_GCM_SHA384`, ML-KEM-1024 and
  ML-DSA-87 only, so `SecP384r1MLKEM1024` does not meet it.
- **PKI:** run a parallel ML-DSA-87 hierarchy; no composite signature is needed for the old root.
- **Validation is separate from the algorithm.** Commercial products used in NSS generally need NIAP
  validation, and certificates issued before 2027 need revalidation before the decade ends.
- Serving both worlds: keep a dedicated CNSA endpoint or profile. One list that satisfies browsers
  (`X25519MLKEM768`) and NSS at once lets a peer negotiate a non-compliant group.

## Audit checklist

- [ ] System categorized (impact level / FIPS 199) and the correct 800-53 baseline (low/moderate/high) inherited then tailored, with justification as code; the privacy baseline applied regardless of impact; SSP/SAP/SAR emitted as OSCAL from the crosswalk rather than hand-maintained documents (§1)
- [ ] If CUI is present: a defined, segmented CUI enclave/boundary — verified in network/IAM config, not asserted; publicly accessible components subnetworked (§2)
- [ ] FIPS-validated (140-3, active CMVP certificate — 140-2 certificates are Historical since 22 Sep 2026) crypto module protects CUI/federal data at rest and in transit; the *loaded* module verified, and it runs in FIPS mode; in cloud, the provider's FIPS-validated endpoints/KMS used and the module recorded in the crosswalk; an existing system still on a 140-2 module has the agency's transition decision recorded (§4)
- [ ] 800-171 revision in use matches the **contract** requirement (CMMC L2 may pin Rev 2); exact requirement IDs confirmed against the primary PDF, not memory (§2)
- [ ] CMMC level matches the contract; SSP + POA&M generated from the control crosswalk and kept current; SPRS score posted where required; annual affirmation wired (§3)
- [ ] AU/audit-logging controls implemented with retention + tamper-evidence; logs reviewed (mechanism, not manual promise) (§2)
- [ ] AC/IA controls: least privilege, separation of duties, MFA for privileged/network access (§2) — enforced by the IdP, not policy prose ([`sota-identity-access`](../../sota-identity-access/SKILL.md))
- [ ] FedRAMP (if applicable): authorization boundary drawn and enforced; asset inventory reconciled continuously; ConMon (scans/POA&M/change control) operating monthly; CRM published (§5)
- [ ] Where FedRAMP 20x applies, control evidence emitted as machine-readable KSIs from the enforcing system; OSCAL used for SSP/SAP/SAR interchange (§5)
- [ ] **CNSA 2.0 applied where it binds, and only there (§6)?** For an NSS system or product: HIGH if a non-CNSA group or signature can be negotiated, or the product has no dated path to ML-KEM-1024 and ML-DSA-87. Test both directions (OpenSSL 3.5+): `openssl s_client -connect <host>:443 -tls1_3 -groups MLKEM1024 -sigalgs mldsa87 -brief </dev/null` must connect, and the same command with `-groups X25519MLKEM768` must fail. For any other system, a claim of "CNSA 2.0 required" without a contract clause is itself the finding.
- [ ] (§0) All statuses/dates in this file re-verified against primary sources (CSRC, fedramp.gov, Federal Register) within the last 6 months
