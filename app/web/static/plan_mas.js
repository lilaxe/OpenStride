// MAS field of the new plan: empty, it shows the estimated level as "auto (17.9)". The training paces are
// not set here: they are a parameter of the Tuning tab (pace zones, as % of MAS or min/km).

function planRenderMas(data) {
  const masInput = document.getElementById("plan-mas");
  if (data.level && !masInput.value.trim()) masInput.placeholder = `auto (${String(data.level.mas)})`;
}
