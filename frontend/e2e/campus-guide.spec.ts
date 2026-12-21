import { expect, test, type Page } from "@playwright/test";
import { mockApi, sseAnswer, engineAnswer } from "./mockApi";
import placement from "./fixtures/placement-guide.json" with { type: "json" };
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
  await input.fill("Tell me more");
  await input.press("Enter");
  const guide = page.locator(".buddy-guide").last();
  await expect(guide).toBeVisible();
  await guide.scrollIntoViewIfNeeded();
  const bounds = await guide.boundingBox();
  expect(bounds!.x + bounds!.width).toBeLessThanOrEqual(page.viewportSize()!.width);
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
    await expect(guide.getByRole("button",{name:"As per Selections"})).toHaveAttribute("aria-pressed","true");
    await expect(guide.getByRole("listitem")).toHaveCount(4);
    await guide.getByText("Show all (8)").click();
    await expect(guide.getByText("RealPage")).toBeVisible();
    await guide.getByRole("button", {name:"Top Packages"}).press("Enter");
    await expect(guide.getByText("Microsoft")).toBeVisible();
    await guide.getByText("Show all (10)").click();
    await expect(guide.getByRole("listitem")).toHaveCount(10);
    await expect(guide.getByText("RealPage")).toHaveCount(0);
    await expect(guide.locator(".guide-poster img")).toBeVisible();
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
  // On a phone the full-page chat keeps its tools in the menu (docs/112).
  await page.getByRole("button",{name:"Open menu"}).click();
  await page.getByRole("button",{name:/Fee .*calculator/i}).first().click();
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

for (const path of ["/", "/?mode=widget"]) {
  test("visit links use the configured visit desk and fit a narrow screen " + path, async ({page}) => {
    await page.addInitScript(() => { document.documentElement.dataset.theme = "dark"; });
    const contact = {
      phone: "90000 12345", whatsapp: "https://wa.me/919000012349?text=Visit",
      address: "SR University, Warangal", visit_page: "https://sru.edu.in/visit-us",
    };
    const card = path === "/" ? {type: "get_contact_and_apply_links", data: {campus_visit: contact}}
      : {type: "campus_visit_contact", ...contact};
    const guide = await openGuide(page, path, card, "Admissions can confirm a time for your visit.");
    await expect(guide.getByRole("link", {name: /Call /})).toHaveAttribute("href", "tel:+919000012345");
    await expect(guide.getByRole("link", {name: "WhatsApp"})).toHaveAttribute("href", contact.whatsapp);
    await expect(guide.getByRole("link", {name: "Visit Us page"})).toHaveAttribute("href", contact.visit_page);
    await expect(guide.getByRole("link", {name: "Get directions"})).toHaveAttribute("href", /Warangal/);
    await expect(page.getByLabel("Mobile Number")).toHaveCount(0);
    expect(await guide.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
  });
}

test("a mixed question keeps the visit desk separate from recruiter rankings", async ({ page }) => {
  const card = {type: "campus_guide", title: "Campus recruiters", topic: "placements",
    groups: [{label: "Top Packages", items: ["Microsoft", "Amazon"]}],
    campus_visit: {phone: "90000 12345", address: "SR University, Warangal"}};
  const guide = await openGuide(page, "/?mode=widget", card, "The visit team can help plan a campus tour.");
  await expect(guide.getByText("Microsoft")).toBeVisible();
  await expect(guide.getByRole("link", {name: "WhatsApp"})).toHaveCount(0);
  await guide.getByText("Plan a campus visit").click();
  await expect(guide.getByRole("link", {name: "WhatsApp"})).toHaveAttribute("href", "https://wa.me/919000012345");
  await expect(page.locator(".message-bubble-row.user")).toHaveCount(1);
});

for (const [path, width] of [["/", 1280], ["/", 360], ["/?mode=widget", 320], ["/?mode=widget", 390]] as const) {
  for (const theme of ["light", "dark"]) {
    test(`placement overview fits ${width}px in ${theme} mode`, async ({ page }) => {
      await page.setViewportSize({ width, height: 844 });
      const question = "Would you like to explore internships or placement preparation for B.Tech ECE?";
      const guide = await openGuide(page, path, placement,
        "SR University offers coding practice and mock interviews before campus drives. These results cover the university as a whole.\n\n" + question);
      await page.evaluate(t => { document.documentElement.dataset.theme = t; }, theme);
      await expect(guide).toHaveCSS("color-scheme", theme);
      await expect(guide.locator("dd")).toHaveText(["₹51 LPA", "₹8–8.5 LPA", "1,300+", "3,500+", "150+"]);
      await expect(guide.locator("time")).toHaveText(["2026", "2025", "2024"]);
      await expect(guide.locator(".guide-years strong")).toHaveText(["₹49.30 LPA", "₹46.38 LPA", "₹51 LPA"]);
      await expect(guide.getByText(/include internships/)).toBeVisible();
      const companies = guide.locator(".guide-years img");
      await expect(companies).toHaveCount(3);
      await expect.poll(() => companies.evaluateAll(els => els.every(el => (el as HTMLImageElement).naturalWidth > 0))).toBe(true);
      const recruiters = guide.getByText("Campus recruiters", {exact:true});
      await expect(guide.locator(".guide-switch")).toBeHidden();
      const preview = guide.locator(".guide-poster img");
      await expect(preview).toBeVisible();
      await expect.poll(() => preview.evaluate(el => (el as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
      const box = (await guide.boundingBox())!;
      // The official image is inline. Keep the results and controls compact at every width.
      const imageBox = (await preview.boundingBox())!;
      expect(imageBox.y - box.y).toBeLessThan(460);
      expect(imageBox.width).toBeLessThanOrEqual(box.width);
      expect(box.height - imageBox.height).toBeLessThan(500);
      expect((await page.getByText(question, {exact:true}).boundingBox())!.y).toBeGreaterThanOrEqual(box.y + box.height);
      for (const row of [".guide-packages", ".guide-counts"]) {
        const offsets = await guide.locator(row + " dd").evaluateAll(els => els.map(el => el.getBoundingClientRect().top));
        expect(Math.max(...offsets) - Math.min(...offsets)).toBeLessThan(1);
      }
      await recruiters.press("Enter");
      await guide.getByRole("button", {name:"As per Selections"}).click();
      await guide.getByText("Show all (8)").click();
      await expect(guide.getByText("RealPage")).toBeVisible();
      await expect(guide.locator(".guide-list img")).toHaveCount(8);
      await guide.getByText("Show less").click();
      await expect(guide.getByText("RealPage")).toHaveCount(0);
      await recruiters.click();
      const poster = guide.getByRole("button", {name:/poster full size/});
      await poster.click();
      const dialog = page.getByRole("dialog", {name:"Placement poster"});
      await expect(dialog.locator("img")).toHaveAttribute("src", placement.poster.image_url);
      await dialog.getByRole("button", {name: "Actual size"}).click();
      const image = dialog.locator("img");
      await expect.poll(() => image.evaluate(el => el.clientWidth)).toBe(1020);
      await dialog.getByRole("button", {name: "Fit to screen"}).click();
      expect((await image.boundingBox())!.width).toBeLessThanOrEqual(width);
      await page.keyboard.press("Escape");
      await expect(poster).toBeFocused();
      expect(await guide.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
      await expect(page.locator(".message-bubble-row.user")).toHaveCount(1);
    });
  }
}

test("a yearly comparison works without totals or recruiter groups", async ({page}) => {
  const { years, includes_internships } = placement.highlights;
  const guide = await openGuide(page, "/?mode=widget", {
    ...placement, view: "years", highlights: { years, includes_internships }, groups: [],
  }, "Here’s how SR University’s highest reported package changed each year.");
  await expect(guide.locator("time")).toHaveCount(3);
  await expect(guide.locator("dl, .guide-recruiters")).toHaveCount(0);
  await expect(guide.locator(".guide-poster img")).toBeVisible();
});

test("Escape closes the enlarged poster before the embedded chat", async ({ page }) => {
  await mockApi(page, {
    "/api/v1/agent/profile": route => route.fulfill({json:{status:"ok",profile:{}}}),
    "/api/v1/agent/stream": route => route.fulfill({
      headers: { "Content-Type": "text/event-stream" }, body: sseAnswer("Placement highlights", { cards: [placement] }),
    }),
  });
  await page.route("**/test-host", route => route.fulfill({
    contentType: "text/html",
    body: `<iframe src="/?mode=widget" width="340" height="720"></iframe>
      <script>window.addEventListener("message", e => {
        if (e.data?.type === "sru-buddy:close") document.querySelector("iframe").hidden = true;
      });</script>`,
  }));
  await page.goto("/test-host");
  const widget = page.frameLocator("iframe");
  const input = widget.getByRole("textbox", {name:/Ask anything|Ask SRU Buddy/}).filter({visible:true}).first();
  await input.fill("Placements");
  await input.press("Enter");
  const poster = widget.getByRole("button", {name:/poster full size/});
  await poster.click();
  const dialog = widget.getByRole("dialog", {name:"Placement poster"});
  await expect(dialog).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(poster).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page.locator("iframe")).toBeHidden();
});
