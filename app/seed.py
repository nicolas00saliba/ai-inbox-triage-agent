"""Synthetic inbox used by the demonstration console.

Senders, companies, and the product they write about are fictional.
Nothing here is client work or a real customer's mail.
"""

SAMPLE_MESSAGES: list[dict] = [
    {
        "idempotency_key": "demo-seed-01",
        "minutes_ago": 4,
        "source": "email",
        "sender": "Maya Ellison <maya.ellison@northwind.example>",
        "subject": "502s on POST /v1/orders since 09:12 UTC",
        "body": (
            "Production checkout is down. POST /v1/orders is returning 502 for every "
            "region since 09:12 UTC. API error rate is effectively 100% and the status "
            "page still shows operational. We need an incident update."
        ),
    },
    {
        "idempotency_key": "demo-seed-02",
        "minutes_ago": 16,
        "source": "form",
        "sender": "Luis Ortega <luis.ortega@lumenfield.example>",
        "subject": "Enterprise quote for 120 seats",
        "body": (
            "We are evaluating Harborlane for the support org. Can we get a quote for "
            "the enterprise plan, 120 seats, and a demo next Tuesday with security "
            "review on the call?"
        ),
    },
    {
        "idempotency_key": "demo-seed-03",
        "minutes_ago": 28,
        "source": "email",
        "sender": "Priya Shah <priya.shah@brightpath.example>",
        "subject": "Please refund invoice 4821 — double charge",
        "body": (
            "We were charged twice for the Pro plan this morning. Please refund invoice "
            "4821. The second charge of $249 hit the card ending 4242. Accounting needs "
            "this reversed today."
        ),
    },
    {
        "idempotency_key": "demo-seed-04",
        "minutes_ago": 39,
        "source": "email",
        "sender": "promo@free-crypto-rewards.example",
        "subject": "You won a crypto airdrop",
        "body": (
            "Congratulations you won a guaranteed crypto airdrop. Click here now to "
            "claim the lottery prize before it expires."
        ),
    },
    {
        "idempotency_key": "demo-seed-05",
        "minutes_ago": 52,
        "source": "email",
        "sender": "Elena Voss <elena.voss@halcyon.example>",
        "subject": "GDPR erasure request",
        "body": (
            "Under GDPR I request complete deletion of my account and all personal data "
            "associated with elena.voss@halcyon.example. Please confirm erasure within "
            "30 days."
        ),
    },
    {
        "idempotency_key": "demo-seed-06",
        "minutes_ago": 70,
        "source": "chat",
        "sender": "Chris Dalton <chris.dalton@example.com>",
        "subject": "Password reset email never arrives",
        "body": (
            "I can't reset my password. The reset email never arrives, including the "
            "junk folder. Username is chris.dalton. Login is blocked."
        ),
    },
    {
        "idempotency_key": "demo-seed-07",
        "minutes_ago": 95,
        "source": "api",
        "sender": "Sam Okonkwo <sam.okonkwo@northwind.example>",
        "subject": "Search API latency after yesterday's release",
        "body": (
            "p95 latency on the search API jumped from 180ms to about 4s after "
            "yesterday's release. Customers are hitting timeouts on the results page. "
            "Not a total failure, but the error budget is burning."
        ),
    },
    {
        "idempotency_key": "demo-seed-08",
        "minutes_ago": 110,
        "source": "chat",
        "sender": "Harper Quinn <harper.quinn@example.com>",
        "subject": "Loved the new assignment view",
        "body": (
            "Just wanted to say thank you. The new assignment view is great and the "
            "keyboard shortcuts are excellent. Huge improvement for our morning triage."
        ),
    },
    {
        "idempotency_key": "demo-seed-09",
        "minutes_ago": 140,
        "source": "email",
        "sender": "Jonah Adler <jonah.adler@example.com>",
        "subject": "This is ridiculous",
        "body": (
            "Nothing works and nobody replies. I have been waiting all week. This is ridiculous."
        ),
    },
    {
        "idempotency_key": "demo-seed-10",
        "minutes_ago": 160,
        "source": "email",
        "sender": "Riley Cho <riley.cho@northwind.example>",
        "subject": "Receipt for the March subscription",
        "body": (
            "Can you resend the receipt for our March subscription? Finance needs it "
            "for the quarterly close. No dispute, just the PDF."
        ),
    },
    {
        "idempotency_key": "demo-seed-11",
        "minutes_ago": 190,
        "source": "email",
        "sender": "Morgan Blake <morgan.blake@example.com>",
        "subject": "Formal notice from counsel",
        "body": (
            "My attorney will file a lawsuit tomorrow unless the missing payout is sent "
            "today. Consider this legal notice."
        ),
    },
    {
        "idempotency_key": "demo-seed-12",
        "minutes_ago": 230,
        "source": "form",
        "sender": "Nina Park <nina.park@lumenfield.example>",
        "subject": "Quick look when you can",
        "body": ("Can someone look at this when you have a minute? Not sure which team owns it."),
    },
]
