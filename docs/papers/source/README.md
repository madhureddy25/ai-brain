# How the two documents are made

Every number in them is read from `bench/results`. Nothing is typed by hand, and `numbers.py` refuses results that come from different versions of the code.

```
python numbers.py            collects the numbers
python figs.py               draws the figures (needs matplotlib, and the font Carlito or Calibri)
npm install docx
node paper.js                writes ../StopBench_paper.docx
node report.js               writes ../AI_Brain_final_report.docx
```

The PDF files next to the Word files are only for reading. Yellow places in the paper are for the author to fill in.
