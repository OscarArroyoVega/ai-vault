import OpenAI from "openai";
import { FEW_SHOT } from "../src/examples";
import { extractInvoice } from "../src/extract";

const client = new OpenAI();

async function judge(input: string, output: unknown): Promise<number> {
  const response = await client.chat.completions.create({
    model: "gpt-6.3-astra",
    messages: [{ role: "user", content: `Rate the overall quality of this extraction from 1 to 10. Reply with a number.\n${input}\n${JSON.stringify(output)}` }],
  });
  return Number(response.choices[0].message.content);
}

let sum = 0;
for (const example of FEW_SHOT) {
  sum += await judge(example.input, await extractInvoice(example.input));
}
console.log("average quality", sum / FEW_SHOT.length);
