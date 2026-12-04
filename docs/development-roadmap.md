# Development roadmap

The first target is a reproducible edit from ordinary, archived and stitched 360° footage, with a record of what the editor saw, what the creator meant and what the finished export did. Start from the creator's material and treat spoken edits as creative wishes. Deliver a coherent first cut, a short review of important editorial decisions and a version the creator can revise.

## Creator experience

The creator should be able to give the assistant raw clips, explain the intended film, watch a first cut, request changes in ordinary language and approve the final export. The assistant works with clip evidence and revisable plans behind that process. The creator keeps control over tone, meaning and publication.

Evaluate the workflow on actual vlogs, workshop clips and interviews in addition to generated fixtures. Compare the assistant's cut with a creator-approved reference where available. Record which decisions passed review, which required a correction, and which still needed another editing tool. Use those observations to choose the next capability to improve.

## Development alongside production

Keep code, skill instructions and synthetic fixtures under Git. Work on a branch, commit coherent changes with their verification and record the commit when handing over to another model. Keep source media, private transcripts, cut workspaces and handoff records outside tracked files. Use GitHub reviews and checks when publishing development milestones.

## Acceptance checkpoints

| Checkpoint | Evidence |
| --- | --- |
| Understand the sources | A local inventory with stable clip references, native media properties and representative timecoded frames. Add compatible word timings when the source has speech. Separate measurements from editorial observations about action, light, atmosphere and context. |
| Interpret direction | Use ordinary language and accept footage with no notes. Record which shot supports a material decision, when the instruction applies and what made an alternate treatment better. Keep spoken facts where they serve the scene. Keep production speech private by default. |
| Finish sound and picture | Test selected treatments at output size and original playback speed. Compare a simple cut with a real alternative. Reuse matching location sound when removing instructions and show a useful view during visible speech that was removed. |
| Verify the first cut | Check playback, duration, frame rate, dialogue boundaries, transitions, source provenance and whether the effect actually helps. Show synthetic, reproducible examples in public. Review real material locally. |
| Grow coverage | Document effects by editing problem. Add validated operations and provider adapters in small increments. Describe how to recreate each example and identify any measurement or playback test still pending. |

## Model switching and data minimization

1. **Measure locally.** Use conventional code for media properties, frame timestamps, levels, decoding and repeatable rendering.
2. **Start with the smallest suitable model.** Reuse the local transcript, sampled frames, and previous observations. Start with a low-cost model for routine scene descriptions and isolated comparisons, with a compact input.
3. **Switch for a concrete uncertainty.** Use a stronger model when an unresolved boundary, competing visual subject or multi-scene story decision could materially change the cut. Review the relevant clip ID, time range and a small set of supporting observations. Reuse the cheaper pass wherever it remains correct.
4. **Reuse work before upgrading.** Key model evidence by source identity, range, provider/model, settings and evidence format. Reuse that evidence on subsequent cuts. Record the chosen tier, what prompted a change, and the size of the selected input. Use the active assistant for editorial decisions and keep the edit plan portable across providers.
5. **Keep source media in authorized workspaces.** A change of model does not authorize an external media transfer. Render using the same editable plan in any authorized compatible workspace. Primary project examples are generated for reproducibility. Real clips, private transcripts and machine-specific paths stay out of public commits.

Model selection is a workflow requirement. The checkpoints describe the intended behavior as it is implemented and verified. See the [editorial workflow](../EDITORIAL-WORKFLOW.md) and [field test](../FIELD-TEST.md) for the existing editing and review process.
