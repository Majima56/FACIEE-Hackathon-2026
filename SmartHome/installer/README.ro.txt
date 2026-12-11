HEARTH-BERRY - PROGRAMUL PENTRU ARDUINO MEGA
=============================================

Acest pachet compileaza si incarca pe placa Arduino Mega programul care citeste
senzorii si comanda usile si luminile. Totul se face cu un singur script, din
acest folder. Nu trebuie sa instalezi Arduino IDE.

{credentials}ATENTIE: PACHETUL CONTINE CHEILE DE CONECTARE (SmartHome/Secrets.h)
{credentials}----------------------------------------------------------------
{credentials}Fisierul Secrets.h contine parola retelei Wi-Fi IoT si cheia placii. Cine il are
{credentials}poate intra in reteaua IoT si se poate da drept placa ta (date false de la senzori).
{credentials} - Nu trimite pachetul pe e-mail, chat sau stick si nu il pune in cloud.
{credentials} - Dupa incarcare sterge folderul SI arhiva descarcata, apoi goleste Cosul de gunoi.
{credentials} - Daca pachetul a ajuns la altcineva, cere administratorului sa schimbe cheile.
{credentials}
{nocredentials}ATENTIE: PACHETUL NU CONTINE CHEILE DE CONECTARE
{nocredentials}-------------------------------------------------
{nocredentials}Inainte de pornire, copiaza fisierul Secrets.h existent (de la placa deja asociata)
{nocredentials}in folderul SmartHome, langa SmartHome.ino. Fara el compilarea se opreste.
{nocredentials}Alternativ, descarca din pagina Sistem pachetul cu credentiale.
{nocredentials}

DE CE AI NEVOIE
---------------
 - un calculator cu {os_name} si conexiune la internet (doar la prima rulare se
   descarca cateva sute de MB: arduino-cli, suportul pentru Mega si bibliotecile);
 - aproximativ 600 MB liberi pe disc;
 - placa Arduino Mega 2560 si un cablu USB de DATE (unele cabluri doar incarca);
 - aproximativ 10 minute la prima rulare, 1-2 minute la urmatoarele.

PASII
-----
1. Dezarhiveaza pachetul.
{windows}   Click dreapta pe fisierul .zip -> "Extrage tot..." -> "Extrage".
{windows}   Nu porni scriptul direct din interiorul arhivei.
{macos}   Dublu-click pe fisierul .zip; apare un folder langa el.
{linux}   Click dreapta pe fisierul .zip -> "Extrage aici" (sau: unzip numele-arhivei.zip).

2. Conecteaza Arduino Mega la calculator cu cablul USB. Daca la placa sunt
   legate usi sau lampi, asigura-te ca nimeni nu e langa ele: placa se reporneste.

3. Porneste scriptul:
{windows}   Dublu-click pe "Install-Arduino.bat".
{windows}   Daca apare "Windows a protejat computerul": "Mai multe informatii" -> "Executare oricum".
{macos}   Click DREAPTA (sau Control + click) pe "Install-Arduino.command" -> "Deschide" -> "Deschide".
{macos}   (Cu dublu-click simplu, macOS poate refuza fisierul descarcat de pe internet.)
{macos}   Daca tot nu merge: deschide Terminal, scrie "bash " (cu spatiu), trage fisierul
{macos}   install.sh din folderul tools in fereastra Terminal si apasa Enter.
{linux}   Deschide un terminal in acest folder (click dreapta -> "Deschide in terminal")
{linux}   si scrie:   bash Install-Arduino.sh
{linux}   apoi apasa Enter.

4. Urmeaza mesajele din fereastra:
   - pasii 1-4 merg singuri (descarcare, instalare, compilare);
   - la pasul 5 apare lista porturilor. Placa originala apare ca "Arduino Mega or
     Mega 2560", iar numarul ei este propus intre paranteze drepte: apasa Enter.
     O placa clona poate aparea ca "necunoscuta"; daca este un singur port in lista,
     acela este. Daca nu esti sigur, deconecteaza placa, ruleaza din nou si vezi ce
     port dispare din lista;
   - confirma cu "d" (sau "y") si Enter.

5. Cand apare "Gata!", intoarce-te in Hearth-Berry, pagina Sistem. In cateva
   secunde trebuie sa apara date noi de la senzori; aplicatia verifica singura
   placa. Abia apoi configureaza usile si luminile in "Usi si lumini".
{credentials}
{credentials}6. Sterge folderul si arhiva descarcata (vezi ATENTIE mai sus).

PROBLEME FRECVENTE
------------------
"Nu am gasit niciun port serial"
   - incearca alt cablu USB (multe cabluri sunt doar de incarcare) si alt port USB;
{windows}   - la placile clona (cip CH340) Windows instaleaza de obicei singur driverul prin
{windows}     Windows Update; asteapta un minut dupa conectare. Daca nu, cauta "driver CH340"
{windows}     pe site-ul producatorului placii.
{macos}   - la placile clona (cip CH340), versiunile recente de macOS au driverul inclus;
{macos}     pe versiuni vechi poate fi nevoie de driverul de la producatorul placii.
{linux}   - verifica cu comanda "ls /dev/ttyACM* /dev/ttyUSB*" daca apare un port nou.

"Incarcarea a esuat" sau mesaje "not in sync" / "timeout"
   - inchide Arduino IDE si orice "Serial Monitor" deschis, apoi ruleaza din nou;
   - verifica daca ai ales portul corect;
   - apasa o data butonul RESET de pe placa chiar inainte de pasul 6.
{linux}
{linux}"Contul tau nu are inca voie sa foloseasca portul USB al placii"
{linux}   Se rezolva o singura data. Scriptul afiseaza comenzile exacte pentru calculatorul
{linux}   tau; numele grupului poate fi "dialout" (Ubuntu, Debian, Mint) sau "uucp" (Arch,
{linux}   Manjaro, CachyOS). Mai jos, inlocuieste GRUP cu numele afisat.
{linux}   1. Copiaza comanda "sudo usermod -aG GRUP numele-tau" afisata, lipeste-o in
{linux}      terminal (Ctrl+Shift+V) si apasa Enter. Scrie parola contului tau si apasa
{linux}      Enter; cat o scrii nu apare nimic pe ecran, este normal.
{linux}   2. Varianta rapida, fara deconectare: in acelasi terminal scrie
{linux}         newgrp GRUP
{linux}      apasa Enter, apoi scrie
{linux}         bash Install-Arduino.sh
{linux}      si apasa Enter. Instalarea porneste din nou si de data asta are acces la port.
{linux}   3. Daca mesajul apare in continuare: salveaza ce ai deschis, inchide programele si
{linux}      iesi din cont din meniul sistemului (de obicei in coltul din dreapta sus sau in
{linux}      meniul de start: "Deconectare", "Iesire din sesiune" sau "Log out"). Pe ecranul
{linux}      de autentificare intra din nou cu parola ta. Daca nu gasesti optiunea,
{linux}      reporneste calculatorul. Deschide apoi din nou terminalul in folderul pachetului
{linux}      si ruleaza "bash Install-Arduino.sh".
{linux}   Verificare: comanda "groups" afiseaza grupurile contului; GRUP trebuie sa apara.

"Fisierul descarcat nu corespunde sumei de control"
   - nu ocoli aceasta verificare. Poate fi o descarcare corupta sau o retea care
     modifica fisierele. Incearca mai tarziu sau din alta retea.

Dupa incarcare nu apar date in Hearth-Berry
   - verifica alimentarea placii si a modulului Wi-Fi;
   - verifica in pagina Sistem daca legatura IoT este activa;
   - cheile din Secrets.h trebuie sa fie cele ale placii asociate la Pi.

CE FACE SCRIPTUL (PENTRU CEI INTERESATI)
-----------------------------------------
 - descarca arduino-cli @@CLI_VERSION@@ de pe downloads.arduino.cc si ii verifica
   amprenta SHA-256 cu valoarea scrisa in script;
 - instaleaza in folderul ".arduino" de aici suportul "arduino:avr" @@AVR_CORE@@
   si bibliotecile @@LIBRARY_LIST@@. Nimic nu se instaleaza in sistem si nu se
   modifica Arduino IDE, daca il ai. Pentru dezinstalare stergi folderul;
 - compileaza folderul SmartHome pentru "arduino:avr:mega" si il incarca pe portul ales.
 - optiuni pentru utilizatori avansati:
{windows}     tools\install.ps1 -CompileOnly | -Port COM5 | -Yes
{linux}     bash tools/install.sh --compile-only | --port /dev/ttyACM0 | --yes
{macos}     bash tools/install.sh --compile-only | --port /dev/cu.usbmodem1101 | --yes

Fisierul manifest.json listeaza amprentele SHA-256 ale surselor din pachet
(pentru verificare, nu este o semnatura digitala). Programul nu este verificat
pe fiecare montaj; verifica cablajul si tensiunile inainte de a lega usi sau lampi.
