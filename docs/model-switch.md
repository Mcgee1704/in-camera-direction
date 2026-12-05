# Model switch

Use the smallest authorized model that can finish one coherent work package. Measurements, timecode conversion, plan checks and rendering use deterministic tools. A lower-cost vision or text model can summarize a bounded set of frames or words. Choose a stronger model when an unresolved scene, audio boundary, story choice or revision changes the outcome. State the specific question and the evidence needed before switching.

## Handoff between assistants

Switch at a work-package boundary. Reuse the current editorial plan, verified timeline, accepted decisions and evidence instead of asking the new model to re-read the entire film. Provide the following in a compact handoff:

- Device restrictions (including any prohibition on local inference), which evidence may leave the workspace and which recipients may receive it.
- Creator brief, current task and the question that justified the switch.
- Workspace-relative plan paths, version, clip IDs and exact source ranges. Include the latest preview timeline and verification result when they exist. For development work include the Git branch, commit and working-tree status.
- Accepted picture and sound choices, pending questions and any audio that is still private or awaiting review.
- The minimum approved frames, audio excerpts or transcript spans needed by the receiving model. Keep the originals in their authorized workspace unless the creator chooses to share them.
- Expected output and a check the receiving model can perform against the evidence. Save its decisions in the [same handoff format](agent-handoff.md) and render a new version when needed.

When including timed words, prefer a transcript with the original clip’s SHA-256 in `source_hash` and build the inventory with `inspect --hash`. The packet builder checks the two identities before including those words. Older transcripts without a source hash require a separate check against the clip.

For an individual handoff, pass `--hosted-only` to `review-packet` when model interpretation belongs with the hosted assistant. Hosted packets include only words whose full recorded time span fits the selected interval. If a boundary cuts through a word, the packet omits its text and marks the transcript as truncated. Regenerate older packets before sharing a restricted interval. The saved packet carries this choice even on a receiving device with local models enabled. FFmpeg measurements stay available.

With the editing computer’s `no-local-ai` setting active, `review-packet` recommends `hosted-routine` for descriptions and `hosted-focused` for questions about meaning, subjects and story. Open the packet in the authorized assistant and provide only the evidence approved for that session. Creating the packet does not transmit it. The `media-check` route still returns measured properties through `review-model` without starting a model.

Record the selected model, reason and evidence size in the review notes. A provider switch can use the receiving client's supported handoff or a new conversation with the shared decision files. The handoff does not need provider credentials in the editing scripts.

## Codex controller

If Codex has the existing `model-switch` skill and its controller, use that skill for same-task model changes. Choose Sol or Luna for suitable implementation and routine packages. Use Astra for a scoped audit when the registered controller supports it. Apply its package boundaries, controller checks and verification before describing a transfer as complete. A hosted client can use the portable evidence handoff above even when that Codex controller is unavailable. The editing skill does not register controllers or initiate cross-provider transfers.
