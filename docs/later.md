# Later

What we postpone on purpose, and why the design lets it wait. Nothing below has been built yet. Read this before you add one of these.

| Postponed | Why it can wait |
| --- | --- |
| A link with the financial system of record | An invoice has a source and a date of transfer. A link fills the same fields later. |
| Meetings, notes and team apps | They are add-ons on the public API. The core does not change. Such a subject gets data classes and permissions of its own, not variants of the roles ([GDR 0023](gdr/0023-roles-data-classes-and-permissions.md)). |
| More roles, for example for a ministry | The roles are a short list in the code. A new one is a line in that list and never something that an instance composes ([GDR 0023](gdr/0023-roles-data-classes-and-permissions.md)). |
| A role for a part, such as a department, a team or a dossier | The part belongs to the role that is given. A role without one keeps meaning the whole instance ([GDR 0023](gdr/0023-roles-data-classes-and-permissions.md)). |
| An instance for every organisation involved | Every instance runs the same code. |
| More than one granter | Digi Gilde formally gets a part of its money through ODI, and another instance can get money from a second ministry. Every fact about a grant already names its granter, so a second one adds a role and a regulation and changes no recorded fact ([GDR 0034](gdr/0034-regulations-name-roles.md)). |
| A portfolio view across programmes | It builds on what instances share with each other. |
| A request that moves from one instance to another | Requester, contractor and budget holder are recorded separately from the start. |
| An overview across all instances | Every instance has the same API and recognises the same person. |
| Splitting an invoice over budget lines | Invoices are counted per assignment. Splitting can be added as an extra fact. |
| Deployment and real sign-in | A person has an identity that is separate from the way of signing in. |
| Calculating VAT | Every amount is recorded as it weighs on the budget. |
| Traffic between organisations over FSC | Instances are linked by a stable identifier, not by an address. It is needed before real data is exchanged. |
| Destroying dossiers after their retention period | Every dossier records its category, period and closing date. |
