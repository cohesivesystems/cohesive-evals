# Stage 10 with offline relation verification

**GPT passed both matched pairs and used 3.6% fewer charged tokens with Cohesive.** In the preceding cohort it used 140% more. The new SDK and the worked example changed together. These are single attempts per starter, with substantial variation even in the unchanged conventional arm.

| Model | Starter | Conventional tokens | Cohesive tokens | Conventional grade | Cohesive grade |
|---|---|---:|---:|---|---|
| GPT | Reviewed | 22,809 | 18,587 | Pass | Pass |
| GPT | Own | 14,422 | 17,300 | Pass | Pass |
| Claude | Reviewed | 20,858 | 25,295 | Runtime error | Pass |
| Claude | Own | 20,663 | 18,157 | EV-09-2 | Pass |

All eight sessions ended normally. Cohesive used 79,339 charged tokens across four passes. Conventional C# used 78,752 across two passes and two unsuccessful attempts. Each pass includes 25 checks and fresh-process readback. GPT's reviewed effort dropped below conventional while the own-starter pair still cost 2,878 more on Cohesive. Claude used 43,452 versus 41,521. Redacted Claude logs do not establish which APIs it tried.

## What changed for GPT

| Both GPT starters | Prior conventional | New conventional | Prior Cohesive | New Cohesive |
|---|---:|---:|---:|---:|
| Through first successful edited build | 27,928 | 29,369 | 29,873 | 21,586 |
| After that build | 15,056 | 7,862 | 73,255 | 14,301 |
| Total charged | 42,984 | 37,231 | 103,128 | 35,887 |
| Commands after build | 4 | 3 | 38 | 8 |
| Commands with reflection markers | 0 | 0 | 25 | 2 |

The [same phase split](https://github.com/cohesivesystems/cohesive-evals/blob/b661c97c61e3bd29492ac886d7f3b9e243f14a06/relations/sequence/materialized-view/twelve/evolution/pilot/STAGE10.md) puts 58,954 of the 67,241 saved Cohesive tokens after the first edited build, an 80.5% decline in that phase. Both GPT sessions ran PreviewAsync successfully. Each used reflection once to obtain the application’s private Plan. Neither inspected private SDK state. Both scratch programs needed a count correction and encountered the operator connection's Enlist=false requirement when separately testing the bindings.

The new Cohesive attempts used 4,661 more uncached input tokens than conventional and generated 6,005 fewer output tokens. The remaining 6,439-token post-build premium was offset by lower through-build cost. Charge is uncached input plus output. Phase boundaries use controller usage updates and cannot attribute exact charges to commands.

## Independent grading

Claude’s [reviewed conventional submission](claude-Conventional-independent-10.cs) passed a string array to a params object array, expanding its elements. PostgreSQL rejected the scalar facility value as a malformed array (22P02). In a separate unscored copy, boxing that argument got past the error. The observer then classified direct array subscripting in the reverse lookup as unsupported. This diagnostic establishes no passing grade. The [own-starter submission](claude-Conventional-cumulative-10.cs) missed the inherited source overflow check at EV-09-2, as did its predecessor in the prior study.

## Provenance

[SDK a11db86d](https://github.com/cohesivesystems/cohesive/commit/a11db86d17c73beb7da4b30c508e8a08abdb6379) adds offline page preview. The Cohesive packet prepended the [basket example](https://github.com/cohesivesystems/cohesive/blob/a11db86d17c73beb7da4b30c508e8a08abdb6379/src/Cohesive.Relations/rooted-view.md#verify-a-compiled-relation-offline) to SDK.md and replaced the SDK feed. Only stage 10 ran. The [prior manifest](https://github.com/cohesivesystems/cohesive-evals/blob/b661c97c61e3bd29492ac886d7f3b9e243f14a06/relations/sequence/materialized-view/twelve/evolution/pilot/names/manifest.json) supplied unchanged requests, contracts, controller versions, models, limits, conventional feed and reviewed starters. Each own-starter run reused the exact stage 9 submission from that cohort. The native SQL observer was fixed before launch. Both references passed disconnected calibration. All 50 driver controls passed and the two seeded defects failed first at EV-10-1.

[Results](results.json) record overrides to the prior manifest, source hashes, counters and verdicts. [Qualification](qualified.json) used the existing qualification runner with the SDK revision overridden for stage 10 only. Historical pins and grades remain unchanged. Sample lookups verify page-local semantics. Live provider behavior and durable maintenance are covered separately by the database grader.
