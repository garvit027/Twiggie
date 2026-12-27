import { useState } from "react";
import {
  Copy,
  Cable,
  Compass,
  ShoppingBag,
  ShieldCheck,
  KeyRound,
  Braces,
  Check,
} from "lucide-react";
import { notify } from "./api";
import "./connect.css";

const groups = [
  {
    title: "Discovery",
    icon: Compass,
    tools: [
      ["search_restaurants", "Find open restaurants by city and cuisine."],
      ["get_menu", "Filter a menu by diet, allergens and budget."],
      ["recommend_dishes", "Suggest dishes by time or past orders.", true],
      ["prepare_usual", "Build a cart from previous deliveries.", true],
    ],
  },
  {
    title: "Cart",
    icon: ShoppingBag,
    tools: [
      ["add_to_cart", "Check constraints before adding a dish."],
      ["view_cart", "Recheck availability, prices and total."],
      ["update_cart_item", "Change portions or swap a dish.", true],
      ["remove_cart_item", "Remove a dish and reset checkout.", true],
    ],
  },
  {
    title: "Checkout & delivery",
    icon: ShieldCheck,
    tools: [
      ["preview_order", "Quote a total valid for five minutes."],
      ["place_order", "Redeem a valid confirmation once."],
      ["track_order", "Follow the simulated delivery."],
      ["cancel_order", "Cancel an eligible order."],
    ],
  },
] as const;

function Snippet({ code, label }: { code: string; label: string }) {
  return (
    <div className="snippet">
      <code>{code}</code>
      <button
        aria-label={"Copy " + label}
        title={"Copy " + label}
        className="icon-btn"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(code);
            notify("Copied " + label);
          } catch {
            notify("Copy unavailable. Select the text to copy it.", true);
          }
        }}
      >
        <Copy size={17} />
      </button>
    </div>
  );
}

export function Connect() {
  const endpoint =
    import.meta.env.VITE_PUBLIC_MCP_URL || location.origin + "/mcp";
  const [client, setClient] = useState(false);
  const profile = {
    diet: "veg",
    allergens: [],
    city: "Bengaluru",
    budget: 500,
  };
  const command = [
    "curl --fail '" + location.origin + "/api/eval/token'",
    "  -H 'Content-Type: application/json'",
    "  -d '" + JSON.stringify(profile) + "'",
  ].join(" \\\n");
  const config = JSON.stringify(
    {
      mcpServers: {
        twiggy: {
          type: "http",
          url: endpoint,
          headers: { Authorization: "Bearer <YOUR_TEST_TOKEN>" },
        },
      },
    },
    null,
    2,
  );
  return (
    <section className="page connect">
      <header className="protocol-intro">
        <div className="protocol-label">
          <Cable size={18} />
          Model Context Protocol
        </div>
        <h1>Connect to Twiggy</h1>
        <p>
          Genie and external assistants share the same ordering tools. Every
          request goes through the same checks for diet, allergens and spending
          limits.
        </p>
      </header>
      <section className="protocol-endpoint">
        <div className="protocol-meta">
          <strong>Server endpoint</strong>
          <span>Streamable HTTP</span>
          <span>Bearer token</span>
        </div>
        <Snippet label="endpoint" code={endpoint} />
        <div className="protocol-meta">
          <Check size={16} /> Simulated orders only · No payments
        </div>
      </section>
      <div className="tool-heading">
        <h2>Tool catalogue</h2>
        <span>8 core · 4 extensions</span>
      </div>
      <div className="tools">
        {groups.map(({ title, icon: Icon, tools }) => (
          <section key={title}>
            <h3>
              <Icon size={19} />
              {title}
            </h3>
            <ul>
              {tools.map(([name, description, extra]) => (
                <li key={name}>
                  <code>{name}</code>
                  {extra && <small>Extra</small>}
                  <p>{description}</p>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
      <aside className="approval-note">
        <ShieldCheck size={23} />
        <div>
          <b>Approval stays with the customer</b>
          <p>
            Clients must ask for approval after showing the preview and ask
            again above ₹2,000. A cart edit invalidates the preview. A valid
            confirmation ID alone cannot prove consent.
          </p>
        </div>
      </aside>
      <h2>Test connection</h2>
      <div
        className="protocol-switch"
        role="group"
        aria-label="Connection examples"
      >
        <button aria-pressed={!client} onClick={() => setClient(false)}>
          <KeyRound size={16} />
          Test token
        </button>
        <button aria-pressed={client} onClick={() => setClient(true)}>
          <Braces size={16} />
          Client JSON
        </button>
      </div>
      <p>
        {client
          ? "Example for HTTP clients. The placeholder represents a private token supplied through the client’s secret manager."
          : "Each request creates an isolated vegetarian profile in Bengaluru with a ₹500 budget. The response contains a private token valid for one hour."}
      </p>
      <Snippet
        label={client ? "client example" : "token command"}
        code={client ? config : command}
      />
    </section>
  );
}
export { Evaluation } from "./Evaluation";
