# Worked examples

Each folder holds a diagram file, the Mermaid merrow writes from it, and light and dark SVGs. `make examples` regenerates them all. The AWS, Kubernetes, Flink and OpenShift ones draw from publisher icon packs, which merrow builds the first time a diagram needs one.

Open an example's folder to see merrow's render. GitHub draws a `.mmd` file with its own Mermaid, which has no icon packs, so an icon shows there as a question mark.

The examples, with the profile each draws in:

| Example | Profile | What it shows |
| --- | --- | --- |
| [pipeline/](pipeline/) | house | The README's quick start, without its icons |
| [aws-web-app/](aws-web-app/) | aws | A web app's edge and tiers, plus a slide-size version |
| [aws-commerce/](aws-commerce/) | aws | An online shop from the generated AWS objects |
| [kubernetes/](kubernetes/) | k8s | A reference repo's profile that extends house |
| [c4-big-bank/](c4-big-bank/) | house | A C4 system context and its services view |
| [bpmn-order/](bpmn-order/) | house | A BPMN order process, from Camunda's examples |
| [oidc-login/](oidc-login/) | house | The OpenID Connect login flow as a sequence |
| [campus-network/](campus-network/) | house | The three-layer campus network model |
| [flink-platform/](flink-platform/) | house | A Flink cluster between Kafka and Iceberg |
| [openshift-platform/](openshift-platform/) | house | OpenShift's control plane, with Red Hat icons |

The AWS ones draw two Availability Zones as one zone marked x2. `web-app-slide` renders with `--destination slide`, which draws the light theme alone. `oidc-login` is a Markdown page holding a Mermaid fence, the way a docs page would hold it, so it has no diagram file.

The sources: Camunda's examples (Apache-2.0), RFC 6749 Section 4.1 and OpenID Connect Core Section 3.1.1, Wikipedia's hierarchical internetworking model, the Flink architecture docs on apache.org, and the OpenShift Container Platform docs (Apache-2.0).

`kubernetes/` and `c4-big-bank/` each hold a small reference repo in `reference/`. `MERROW_REFERENCES` takes a JSON list of them:

```bash
env MERROW_REFERENCES='["docs/examples/kubernetes/reference"]' merrow graph render --profile k8s docs/examples/kubernetes/components.yaml --out out
```
