import { expect, test, type Page } from "@playwright/test";
import { mockApi, sseAnswer, engineAnswer } from "./mockApi";
import feeConfig from "../src/data/feeConfig.json" with { type: "json" };

test.use({ viewport: { width: 360, height: 790 } });

async function openGuide(page: Page, path: string, card: unknown, answer: string) {
  await mockApi(page, {
    "/api/v1/agent/profile": route => route.fulfill({json:{status:"ok",profile:{}}}),
    "/api/v1/agent/stream": route => route.fulfill({
      headers: { "Content-Type": "text/event-stream" }, body: sseAnswer(answer, { cards: [card] }),
    }),
  });
  await page.goto(path);
  const input = page.getByRole("textbox", {name:/Ask anything|Ask SRU Buddy/}).filter({visible:true}).first();
  if (path === "/") await page.getByRole("button", {name: "Open SRU Buddy AI Assistant"}).click();
  await input.fill("Tell me more");
  await input.press("Enter");
  const guide = page.locator(".buddy-guide").last();
  await expect(guide).toBeVisible();
  await guide.scrollIntoViewIfNeeded();
  const bounds = await guide.boundingBox();
  expect(bounds!.x + bounds!.width).toBeLessThanOrEqual(360);
  return guide;
}

for (const path of ["/", "/?mode=widget"]) {
  test("recruiter lists respond to taps and keyboard without posting another message " + path, async ({page}) => {
    const card = {
      type: "campus_guide", title: "Campus recruiters", topic: "placements", initial: 1,
      groups: [
        { label: "Top packages", items: ["Microsoft", "Amazon", "ServiceNow", "Salesforce", "PayPal", "JP MorganChase", "Flipkart Neev", "Infosys", "TCS", "BNP Paribas"] },
        { label: "By selections", items: ["Accenture", "Cognizant", "CapGemini", "TCS", "Virtusa", "Infosys", "BNP Paribas", "RealPage"] },
      ], poster: { image_url: "/placements-three-years.png", image_alt: "Placement highlights" },
    };
    const guide = await openGuide(page, path, card, "Accenture and Cognizant lead by selections.");
    await expect(guide.getByRole("button",{name:"By selections"})).toHaveAttribute("aria-pressed","true");
    await expect(guide.getByRole("listitem")).toHaveCount(4);
    await guide.getByText("Show all (8)").click();
    await expect(guide.getByText("RealPage")).toBeVisible();
    await guide.getByRole("button", {name:"Top packages"}).press("Enter");
    await expect(guide.getByText("Microsoft")).toBeVisible();
    await guide.getByText("Show all (10)").click();
    await expect(guide.getByRole("listitem")).toHaveCount(10);
    await expect(guide.getByText("RealPage")).toHaveCount(0);
    await expect(guide.locator("img")).toBeHidden();
    await guide.locator(".guide-poster summary").click();
    await expect(guide.locator("img")).toBeVisible();
    await expect(page.locator(".message-bubble-row.user")).toHaveCount(1);
  });

  test("hostel details open in place " + path, async ({page}) => {
    const card = { type: "campus_guide", title:"Hostel facilities", topic:"hostel", initial:0,
      groups:[
        {label:"Rooms", items:[{title:"Spacious Rooms", detail:"AC and non-AC rooms."},
          {title:"Well-Furnished Living Spaces", detail:"A bed, mattress, study desk, chair and wardrobe."}]},
        {label:"Daily life", items:[{title:"Utilities", detail:"RO-purified water on every floor."}]},
        {label:"Safety", items:[{title:"Security", detail:"Biometric access checkpoints."}]},
      ]};
    const guide = await openGuide(page,path,card,"You get a bed and a study desk in your room.");
    await guide.getByText("Well-Furnished Living Spaces").click();
    await expect(guide.getByText(/mattress/)).toBeVisible();
    await guide.getByRole("button",{name:"Daily life"}).click();
    await expect(guide.getByText(/RO-purified/)).toBeVisible();
    await guide.getByRole("button",{name:"Safety"}).click();
    await expect(guide.getByText(/Biometric/)).toBeVisible();
    await expect(guide.getByText("Campus recruiters")).toHaveCount(0);
  });
}

test("all programme and exam selections are reachable and AIML resets with the parent branch", async ({page}) => {
  const asked: {program:string;specialization:boolean}[] = [];
  await mockApi(page,{"/api/v1/agent/calculate":(route, body)=>{
    asked.push(body);
    return route.fulfill({json:engineAnswer({...body, program:"btech_cse"})});
  }});
  await page.goto("/");
  await page.getByRole("button",{name:/Fee .*Calculator/}).first().click();
  const course = page.locator("#calc-prog-select");
  const exam = page.locator("#calc-exam-select");
  const spec = page.getByLabel("Specialisation", {exact:true});
  for (const program of feeConfig.programs) {
    await course.selectOption(program.id);
    for (const option of program.exams) {
      await exam.selectOption(option.key);
      await expect(exam).toHaveValue(option.key);
    }
  }
  await course.selectOption("btech_ece");
  await spec.selectOption("AIML");
  await exam.selectOption("state_board");
  await page.getByLabel(/Enter Your Score/).fill("92%");
  await expect.poll(() => asked.at(-1)?.program).toBe("btech_ece");
  expect(asked.at(-1)?.specialization).toBe(true);
  await expect(page.getByText(/Your estimate for B.Tech ECE · AIML/)).toBeVisible();
  await course.selectOption("btech_cse");
  await expect(spec).toHaveValue("");
  await expect.poll(() => asked.at(-1)?.program).toBe("btech_cse");
  expect(asked.at(-1)?.specialization).toBe(false);
  await spec.selectOption("AIML");
  await expect.poll(() => asked.at(-1)?.specialization).toBe(true);
  await expect(page.getByText(/Your estimate for B.Tech CSE · AIML/)).toBeVisible();
});
