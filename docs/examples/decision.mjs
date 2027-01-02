// Node.js, not browser code. Only the local host application holds the token.
const token = process.env.AGENT_ME_DEMO_TOKEN;
const language = process.argv[2] ?? "en";
if (!token) throw new Error("Set AGENT_ME_DEMO_TOKEN to the temporary workspace token.");
if (!["en", "zh"].includes(language)) throw new Error("Usage: decision.mjs [en|zh]");

const [question, reply] = language === "zh"
  ? ["设计评审", "异地"]
  : ["Design review", "Remote"];

async function ask(follow) {
  const response = await fetch("http://127.0.0.1:8765/api/v1/personal/twin", {
    method: "POST",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: JSON.stringify({ question, language, follow }),
    redirect: "error",
    signal: AbortSignal.timeout(5000),
  });
  if (response.status === 409) throw new Error("Evidence changed. Ask again from the start.");
  if (!response.ok) throw new Error(`Twin request failed: HTTP ${response.status}`);
  return response.json();
}

const { patterns } = await ask();
const rule = patterns.find((item) => item.context === question);
const branch = rule?.branches.find((item) => item.value === reply);
if (!branch) throw new Error("No matching branch. Check the demo language.");

// The fictional reviewer chose this condition. In an app, ask the owner instead.
const { focus } = rule;
const result = await ask({ ...focus, replies: [...focus.replies, branch.value] });
console.log(result.answer); // Historical evidence, not permission to book a meeting.
