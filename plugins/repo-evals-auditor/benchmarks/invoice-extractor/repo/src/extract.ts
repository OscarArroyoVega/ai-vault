import OpenAI from "openai";
import { FEW_SHOT } from "./examples";

const client = new OpenAI();

export type Invoice = { vendor: string; total: number };

export async function extractInvoice(text: string): Promise<Invoice> {
  const response = await client.chat.completions.create({
    model: "gpt-6.3-astra",
    messages: [
      { role: "system", content: `Extract the invoice as JSON. Examples: ${JSON.stringify(FEW_SHOT)}` },
      { role: "user", content: text },
    ],
  });
  return parseInvoice(response.choices[0].message.content ?? "");
}

export function parseInvoice(raw: string): Invoice {
  const start = raw.indexOf("{");
  const end = raw.lastIndexOf("}");
  const data = JSON.parse(raw.slice(start, end + 1));
  return { vendor: data.vendor, total: data.total ?? 0 };
}
