// Few-shot examples placed in the extraction prompt.
export const FEW_SHOT = [
  { input: "ACME Corp. 2 x Bolt @ 3.00. Total 6.00", output: { vendor: "ACME Corp", total: 6 } },
  { input: "Globex. 1 x Fan @ 40.00. Total 40.00", output: { vendor: "Globex", total: 40 } },
  { input: "Initech. 5 x Paper @ 4.00. Total 20.00", output: { vendor: "Initech", total: 20 } },
];
