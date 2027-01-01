import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { messages } from "./i18n";
import { PersonalWorkspace } from "./PersonalWorkspace";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const instant = "2025-01-01T00:00:00Z";
const focus = { topic: "a".repeat(64), version:"b".repeat(64), replies:[] };
function snapshot(resolved: boolean) {
  return { as_of:instant, known_at:instant, counts:{ decision:4 },
    answer: resolved ? "By train." : "Which day?", brief:"", core:[], archive:[], related:[],
    changes:[], disputed:[], total_disputes:0,
    patterns:[{
      focus: resolved ? { ...focus, replies:["weekday"] } : focus, context:"Journey", alternatives:["train","car"],
      counts:resolved ? { train:2 } : { train:2,car:2 }, winner: resolved ? "train":null, total: resolved ? 2:4,
      evidence:[], given:resolved ? ["day=weekday"]:[], replay:{ considered:4,comparable:0 },
      pivot:resolved ? null:"day", branches:resolved ? [] : [{ value:"weekday",winner:"train",support:2,total:2 }],
    }] };
}

async function setup(bookmarks=false) {
  const requests:{ url:string; body?: unknown }[] = [];
  vi.stubGlobal("fetch",vi.fn(async (url:string, init:RequestInit) => {
    const body=init.body ? JSON.parse(String(init.body)) : undefined;
    requests.push({url,body});
    const result = bookmarks && body?.question ? {
      ...snapshot(false), patterns:[], answer:"A dated entry.",
      trail:[{ topic:"sketch", path:"memory/1@2", version:"d".repeat(64) }]
    } : snapshot(!!body?.follow);
    return new Response(JSON.stringify(url.endsWith("/twin") ? result : []));
  }));
  render(<PersonalWorkspace external text={messages.en.personalWorkspace}/>);
  fireEvent.change(screen.getByLabelText(/Workspace token/),{target:{value:"synthetic-token"}});
  fireEvent.click(screen.getByRole("button",{name:/Unlock/}));
  const toggle=await screen.findByRole("button",{name:"My twin"});
  expect(requests).toHaveLength(2);
  fireEvent.click(toggle);
  return {requests,area:within(await screen.findByRole("region",{name:"Twin memory"}))};
}

it("pays for a targeted check, keeps the suggestion out of the actual-choice field and proposes only a reviewed user answer",async()=>{
  const {requests,area}=await setup();
  fireEvent.click(await area.findByRole("button",{name:/weekday/}));
  await area.findByText("By train.");
  expect(requests.at(-1)?.body).toEqual({language:"en",question:"",follow:{...focus,replies:["weekday"]}});
  const actual=area.getByLabelText("Actual choice");
  expect(actual).toHaveValue("");
  fireEvent.change(actual,{target:{value:"car"}});
  fireEvent.change(area.getByLabelText("My reason"),{target:{value:"Luggage"}});
  fireEvent.click(area.getByRole("button",{name:"Save for review"}));
  await waitFor(()=>expect(screen.queryByText("By train.")).not.toBeInTheDocument());
  expect(requests[4].body).toMatchObject({context:"Journey",constraints:["day=weekday"], selected:"car",rationale:"Luggage"});
  expect(requests[4].url).toMatch(/\/decisions$/);
  expect(requests.some(r=>/confirm|chat/.test(r.url))).toBe(false);
});

it("unmounts the entire view on lock and never sends the private question to chat",async()=>{
  const {requests,area}=await setup();
  await area.findByText("Which day?");
  fireEvent.change(area.getByLabelText("Find in my history"),{target:{value:"private draft"}});
  fireEvent.click(screen.getByRole("button",{name:/^Lock/}));
  expect(screen.queryByDisplayValue("private draft")).not.toBeInTheDocument();
  expect(screen.queryByText("Which day?")).not.toBeInTheDocument();
  expect(requests).toHaveLength(3);
});

it("passes only the trail for the same snapshot and resets it on rewind", async () => {
  const {requests,area}=await setup(true);
  await area.findByText("Which day?");
  const input=area.getByLabelText("Find in my history");
  fireEvent.change(input,{target:{value:"first #sketch"}});
  fireEvent.click(area.getByRole("button",{name:"Refresh view"}));
  fireEvent.click(await area.findByRole("button",{name:"Next entry"}));
  await area.findByText("A dated entry.");
  expect(requests.at(-1)?.body).toEqual({
    question:"Next entry", language:"en", calendar_zone:expect.any(String),
    trail:[{topic:"sketch",path:"memory/1@2",version:"d".repeat(64)}],
  });
  expect(input).toHaveValue("");
  fireEvent.click(area.getByLabelText("Infer direction for short follow-ups"));
  fireEvent.click(area.getByRole("button",{name:"Previous entry"}));
  await area.findByText("A dated entry.");
  expect(requests.at(-1)?.body).toMatchObject({question:"Previous entry", compass:false});
  fireEvent.change(area.getByLabelText("Effective at"),{target:{value:"2025-01-31T00:00"}});
  expect(area.queryByRole("button",{name:"Next entry"})).not.toBeInTheDocument();
  fireEvent.change(input,{target:{value:"first #sketch"}});
  fireEvent.click(area.getByRole("button",{name:"Refresh view"}));
  fireEvent.click(await area.findByRole("button",{name:"Clear thread"}));
  await area.findByText("Which day?");
  for (const call of requests.slice(-2)) expect(call.body).not.toHaveProperty("trail");
});
