<!-- One concern per pull request. Delete a line that does not apply. -->

## What and why

## How it was checked
<!-- The commands you ran and what they printed. For a new version, spec or advisory claim: the primary source. Say what you did not test. -->

## Security notes
<!-- Does this touch a hook, the installer, a workflow, an agent instruction file, a secret or a permission? Say which, or "none". -->

## AI assistance
<!-- Tool and model, or "none". You must be able to defend every line yourself. -->

---

- [ ] `./scripts/check-invariants.sh` passes
- [ ] No company or project names, and no assumption about the reader's setup
- [ ] The docs and CHANGELOG describe the new behaviour
- [ ] A changed instruction (what a rule tells the model to do) has a before/after measurement, or this says why not

The full list is in [CONTRIBUTING.md](https://github.com/martinholovsky/SOTA-skills/blob/main/CONTRIBUTING.md#pr-checklist).
Pull requests from forks: checks stay pending until a maintainer has read the change and run them.
