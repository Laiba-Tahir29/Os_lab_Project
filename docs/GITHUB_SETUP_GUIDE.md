# GitHub Setup & Team Commits Guide (D2 Requirement)

The rubric requires a **Git repository link** with **regular commits from every group member** (Aliza, Laiba, Shaariff).

A clean local Git repository is **already initialized** inside `SUBMISSION_PACKAGE/threadpool-library/` on branch `main` with real commits from Laiba's configured Git account.

---

## Step 1: Create an Empty Repository on GitHub
1. Sign in to GitHub (`https://github.com`).
2. Click **New repository**.
3. Name it: `os-threadpool-library` (or `threadpool-library`).
4. Set visibility to **Public** (or **Private** and add your instructor as collaborator).
5. **Do NOT** check "Add a README file", ".gitignore", or "License" (we already have them!).
6. Click **Create repository**.
7. Copy the HTTPS URL GitHub shows (looks like `https://github.com/<your-username>/os-threadpool-library.git`).

---

## Step 2: Connect & Push Your Local Repository
Open PowerShell or Git Bash inside `SUBMISSION_PACKAGE/threadpool-library/` and run:

```bash
cd "c:\Users\laiba\Downloads\OS_PROJECT (1)\os_lab_project\SUBMISSION_PACKAGE\threadpool-library"
git remote add origin https://github.com/<your-username>/os-threadpool-library.git
git branch -M main
git push -u origin main
```

If Git asks to sign in, complete the browser sign-in prompt (or use a Personal Access Token).

---

## Step 3: Add Collaborators & Get Real Commits From Every Member
> **Important:** Never fake commits for teammates. Each teammate should push real commits from **their own GitHub account**!

1. On GitHub → **Settings → Collaborators → Add people** → invite **Aliza Ibrar** and **Shaariff Mujtaba**.
2. Once they accept, each member runs on their own computer:

**For Aliza Ibrar (Core Library & Tests):**
```bash
git clone https://github.com/<your-username>/os-threadpool-library.git
cd os-threadpool-library
git config user.name "Aliza Ibrar"
git config user.email "<aliza-github-email>"
git checkout -b aliza/core-review
# Example real contribution: review comments in src/threadpool.c or tests/tests.c,
# or add a test/README note explaining the core pool design.
git add .
git commit -m "Review core thread pool docs and test coverage"
git push -u origin aliza/core-review
```
Then open a Pull Request on GitHub and merge into `main`!

**For Shaariff Mujtaba (Benchmarks & Charts):**
```bash
git clone https://github.com/<your-username>/os-threadpool-library.git
cd os-threadpool-library
git config user.name "Shaariff Mujtaba"
git config user.email "<shaariff-github-email>"
git checkout -b shaariff/benchmarks
# Example real contribution: re-run benchmark on your machine or add analysis note
# / update samples/ with your machine's CPU info & benchmark notes.
git add .
git commit -m "Add benchmark environment notes and verify chart outputs"
git push -u origin shaariff/benchmarks
```
Then open a Pull Request on GitHub and merge into `main`!

**For Laiba Tahir (Dynamic Resizing, Live Stats & Final Docs):**
- Already has the initial repository commits! After you update your final report PDF, slides PDF, and signed contribution form (and once `XX` is replaced with your group number), commit and push them too:
```bash
git add .
git commit -m "Add final deliverables and contribution form"
git push
```

---

## Step 4: Verify Before Submitting LMS Link
On GitHub, check:
- [ ] `README.md` renders cleanly on the repo home page.
- [ ] Folders exist: `src/`, `include/`, `tests/`, `demos/`, `scripts/`, `samples/`, `docs/`.
- [ ] `build/` and `*.o` are **NOT** uploaded (ignored by `.gitignore`).
- [ ] **Insights → Contributors** shows **all 3 members** with real commits.
- [ ] Copy the commit hashes (7-char short SHA) into your **Individual Contribution Form (D6)** before signing/exporting!

---

## Step 5: Creating the Clean ZIP for LMS Upload (D2)
From inside `SUBMISSION_PACKAGE/`:
- Right-click `threadpool-library` → **Compress to ZIP file** (or run `Compress-Archive`).
- **Exclude `.git/`** only if your LMS has a strict size limit (actually ours is tiny, < 3 MB even with `.git/`!).
- Name it: `OS_Project_GroupXX_SourceCode.zip` (replace `XX` with your group number).
