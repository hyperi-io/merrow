# bpmn-order

A BPMN order process, from Camunda's examples.

![L4 Detail -- Create invoice sub-process. Inside the sub-process, one external task creates the invoice. Redrawn from the Camunda BPM order-handling example (Apache-2.0).](create-invoice-light.svg#gh-light-mode-only)
![L4 Detail -- Create invoice sub-process. Inside the sub-process, one external task creates the invoice. Redrawn from the Camunda BPM order-handling example (Apache-2.0).](create-invoice-dark.svg#gh-dark-mode-only)

*Figure 1. L4 Detail -- Create invoice sub-process.* Source: [create-invoice.yaml](create-invoice.yaml), Mermaid: [create-invoice.mmd](create-invoice.mmd).

![L4 Detail -- Order process. A timer starts the process each time an order is received. A sub-process creates the invoice. If an invoice id is set while it runs, the process archives the invoice as an external task. Redrawn from the Camunda BPM order-handling example (Apache-2.0).](order-light.svg#gh-light-mode-only)
![L4 Detail -- Order process. A timer starts the process each time an order is received. A sub-process creates the invoice. If an invoice id is set while it runs, the process archives the invoice as an external task. Redrawn from the Camunda BPM order-handling example (Apache-2.0).](order-dark.svg#gh-dark-mode-only)

*Figure 2. L4 Detail -- Order process.* Source: [order.yaml](order.yaml), Mermaid: [order.mmd](order.mmd).
