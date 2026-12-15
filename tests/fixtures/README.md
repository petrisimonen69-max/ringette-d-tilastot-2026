[README.md](https://github.com/user-attachments/files/36376531/README.md)
# Ringette D: pelaajatilastojen korjauspaketti

Tämä paketti perustuu kuuteen oikeaan getMatch-vastaukseen. Se korvaa vain pelaajatilastojen kerääjän, testit ja GitHub Actions -työnkulun. Se säilyttää nykyisen data/tilastot.json-tiedoston joukkue- ja ottelutiedot.

## Käyttöönotto GitHubin verkkoselaimessa
1. Avaa https://github.com/petrisimonen69-max/ringette-d-tilastot-2026
2. Korvaa kerain.py kokonaan.
3. Korvaa .github/workflows/paivita.yml kokonaan.
4. Korvaa tests/test_kerain.py kokonaan.
5. Luo tests/fixtures-kansio ja lataa siihen kaikki kuusi paketin getMatch_*_2.json-tiedostoa. Näitä testit tarvitsevat. Testiaineisto sisältää julkisia junioripelaajien nimiä; varmista, että niiden tallentaminen julkiseen GitHub-repositorioon on asianmukaista. Jos ei ole, älä julkaise testifixturejä julkisesti, vaan käytä yksityistä testausympäristöä.
6. Tallenna muutokset main-haaraan.
7. Actions > Paivita ringettetilastot > Run workflow.
8. Tarkista testit ja keruuraportti. Jos yksikin ottelu epäonnistuu, vanhaa tilastot.json-tiedostoa ei korvata.

## Testattu
- Kuusi todellista ottelua: 87 maalia, 74 syöttöä, 161 pistettä.
- D-sarja, ajanjakso ja ottelun Played-tila.
- Pisteiden ja maalimäärän täsmäytys.
- Pelaajien yhdistäminen pelaaja-, joukkue- ja sarjatunnisteella.

## Rajaukset
- GitHubin live-API-ajoa ei ole vielä varmennettu tällä versiolla.
- Ohjelma käsittelee vain data/tilastot.json-tiedostossa valmiiksi olevat päättyneiksi merkityt ottelut.
- Koko Suomen D-sarjojen kattavuus ei ole varmennettu.
- Rangaistusminuutit lasketaan 2min-tapahtumista; muut rangaistuslajit edellyttävät erillistä tarkistusta.
- Tämä versio ei päivitä otteluluetteloa, vaan säilyttää nykyiset tiedot.
