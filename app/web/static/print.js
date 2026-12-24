// Printable page of a plan (app/plan/print_page.py): draws the icons, gives the text the largest size with which the weeks hold
// on one page, then opens the print window.

const PAGE_PX = ((194 * 96) / 25.4) * 0.985; // height of an A4 landscape page between its margins (print.css), and some slack
const PRINT_PT = { largest: 10, full: 7.6, smallest: 6.2, several: 7.2 }; // `full`: under it, the times are left out

// Size of the text, in points: whole tiles first, then the compact ones; several pages when the plan is too long
function printFit() {
  const fits = (pt) => { document.body.style.fontSize = `${pt}pt`; return document.body.offsetHeight <= PAGE_PX; };
  for (const [compact, least] of [[false, PRINT_PT.full], [true, PRINT_PT.smallest]]) {
    document.body.classList.toggle("compact", compact);
    for (let pt = PRINT_PT.largest; pt >= least; pt -= 0.2) if (fits(pt)) return;
  }
  fits(PRINT_PT.several);
}

document.querySelectorAll("[data-icon]").forEach((node) => { node.innerHTML = sportIcon(node.dataset.icon, ""); }); // icons.js
addEventListener("load", async () => {
  await document.fonts.ready;
  printFit();
  print();
});
