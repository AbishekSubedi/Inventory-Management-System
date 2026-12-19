for (const canvas of document.querySelectorAll("[data-chart]")) {
  const series = JSON.parse(canvas.closest("section").querySelector(".chart-series").textContent);
  new Chart(canvas, {
    type: canvas.dataset.chart,
    data: {labels:series.map(([label]) => label), datasets:[{
      label:"Amount", data:series.map(([,value]) => value),
      borderColor:"#316b38", backgroundColor:"#598052"
    }]},
    options: {responsive:true, maintainAspectRatio:false, animation:false,
      plugins:{legend:{display:false}}, scales:{y:{beginAtZero:true}}}
  });
}
