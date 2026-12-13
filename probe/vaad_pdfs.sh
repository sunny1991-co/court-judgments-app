set +e
UA="AdvocateLegalCatalogue/1.0"
sudo apt-get install -y -qq poppler-utils >/dev/null 2>&1
for pg in https://vaad.up.gov.in/ https://vaad.up.gov.in/Site_Map_Form.aspx https://vaad.up.gov.in/Important_Links_Form.aspx; do
  curl -sk -A "$UA" -m 30 "$pg" | grep -oi 'href="[^"]*\.pdf[^"]*"' ; done | sort -u > links.txt
cat links.txt
grep -o '"[^"]*"' links.txt | tr -d '"' | while read u; do
  case "$u" in http*) U="$u";; /*) U="https://vaad.up.gov.in$u";; *) U="https://vaad.up.gov.in/$u";; esac
  curl -sk -A "$UA" -m 90 -L "$U" -o f.pdf -w "=== $U %{http_code} %{content_type} %{size_download}\n"
  head -c5 f.pdf; echo; sha256sum f.pdf | cut -c1-64; pdfinfo f.pdf 2>/dev/null | grep -E "Pages|Title"
  pdftotext -l 2 f.pdf - 2>/dev/null | tr -s ' \n' ' ' | cut -c1-500; echo
done
