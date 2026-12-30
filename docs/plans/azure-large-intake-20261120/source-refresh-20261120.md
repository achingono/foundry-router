# Microsoft contract refresh

Retrieved these public Microsoft Learn pages on November20,2026; all returned HTTP200. This is documentation evidence, not an inference or deployment result.

| Source | Current page date | Observed contract |
| --- | --- | --- |
| [Responses](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/responses) | 2026-08-18 | Up to50 images; each image file and combined prompt/images under512MB. PDF files individually under50MB; combined files limit50MB. These remain content/file statements, not a general serialized JSON maximum. |
| [Embeddings](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/embeddings) | 2026-07-22 | 8,192 tokens per input,2,048 input items,300,000 aggregate tokens. These do not establish a byte cap. |
| [Claude models](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/concepts/claude-models) | 2026-09-21 | Page remains available. No new Azure-hosted wire-byte ceiling was established by this refresh. |
| [MAI models](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/use-foundry-models-mai-image) | 2026-09-21 | Prompt parameter states maximum context length32,000 tokens; this is not a byte cap. |
| [Container Apps scaling](https://learn.microsoft.com/en-us/azure/container-apps/scale-app) | 2026-05-19 | Automatic scaling is horizontal replica scaling. Known limitations explicitly state: “Vertical scaling isn't supported.” CPU/memory must be selected separately. |
| [Container Apps storage](https://learn.microsoft.com/en-us/azure/container-apps/storage-mounts) | 2026-10-13 | Total ephemeral storage per replica is1GiB at<=0.25vCPU,2GiB at<=0.5,4GiB at<=1, and8GiB above1vCPU. This is a platform allocation, not proof of currently free scratch space. |

The earlier content/wire distinction and separate provider semantics remain applicable. Runtime and native resource acceptance must still measure the selected representation, resource limits, scratch headroom and cleanup.
