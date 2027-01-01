# Take texts or personal data out of a PDF

1. Read the text first (`pdfblood read FILE`) and note who is named, also people who stand only in a sentence.
2. Write what has to go into a file, one name or other text on each line. Not into the command.
3. Run one of these. Each writes a new file without the text itself, then reads it again to prove that it is gone.

```sh
pdfblood redact FILE --text-file names.txt -o OUT.pdf        # finds other forms too: J. Roe, Roe, Jane; also in fields, notes, links and hidden text
pdfblood redact FILE --profile hipaa --strict -o OUT.pdf     # no list, and the paper leaves the house: takes all that nothing explains
pdfblood redact FILE --profile hipaa --mark label -o OUT.pdf # only what pii finds, and it misses things; court and all are the other profiles
pdfblood redact FILE --area 1:72,90,300,110 -o OUT.pdf       # all in a box: PAGE:X0,TOP,X1,BOTTOM
```

The profiles are made for papers of the United States in English. For other papers give a list, or `--strict`.

4. Read standard error. **Exit status 6 is no failure**: OUT.pdf was written, and somebody has to look at it. With 4 nothing was written.
5. Look at the pages it names: text in a picture or a scan is not searched and stays. Cover it with `--area`, or tell the user that it is still there.

Tell the user, each time:
- which pages have pictures or scans, and which words still stand;
- that a person has to look at the result before it is given away;
- that FILE still holds everything. Delete the list of names when you are done, if you made it: it holds what was taken out.

Never say that all personal data is gone, that a file is free of it or safe to share, or that it meets a law.

## Only look for personal data

```sh
pdfblood pii FILE                    # type, place, how sure; values half hidden
pdfblood pii FILE --sure low         # also every number, date and name that no rule knows
```

It finds numbers, dates, addresses and names that a label announces. Of names that stand only in a sentence it knows the usual ones and misses others: give those
with `--text-file FILE`, or `--text-file -` for standard input.
`unread` are scans and pictures, `look` are pages with numbers, names or old dates that no rule knows: name these pages to the user and say that somebody has to look at them.
Numbers of type `id` stand beside people under a head that `look` names: read the head to tell what they are. `--profile hipaa` takes these by itself on pages of patients.
