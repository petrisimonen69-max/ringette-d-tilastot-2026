# Ringette D-juniorit 2026

GitHub Pages -käyttöliittymä ja GitHub Actions -tiedonkeruu. Ei paikallista Python-asennusta.

## Käyttöönotto GitHubin verkkoselaimessa
1. Lisää kaikki tämän paketin tiedostot repositorion juureen. Säilytä `.github/workflows/paivita.yml` -hakemistorakenne.
2. Avaa **Settings > Pages**. Valitse **Deploy from a branch**, **main** ja **/(root)**, sitten Save.
3. Avaa **Actions > Paivita ringettetilastot > Run workflow**.
4. Odota työn päättymistä ja avaa GitHub Pages -sivu.
5. Jos Actions ei voi kirjoittaa: **Settings > Actions > General > Workflow permissions > Read and write permissions**.

## Tärkeät rajoitukset
- Tulospalvelun sivujen todellista HTML-taulukkorakennetta ei ole voitu vahvistaa. Ensimmäinen ajo voi palauttaa virheen tai nolla riviä.
- Kaikki kolme aluetta löytyvät vain, jos sarjaluettelon linkit ovat julkisesti näkyvissä ja tunnistettavissa. Etelä-Suomen `D_ES` on mukana lähtöosoitteena.
- Koko kauden aggregaatit eivät ole sama asia kuin 1.8.–31.12.2026 rajatut tilastot.
- Julkaise vain tietoja, jotka ovat tarkoitettu julkiseen käyttöön. Älä lisää tunnuksia tai salaisuuksia repositorioon.
- GitHub Actions -ajot voivat viivästyä; ajoaikataulu ei ole taattu.
