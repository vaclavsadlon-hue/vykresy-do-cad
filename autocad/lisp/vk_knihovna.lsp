;;; vk_knihovna.lsp - kresleni ciste prekresleneho vykresu v AutoCADu (projekt Vykresy do CAD)
;;; Soubor je jen ASCII. Cestina prichazi z generatoru jako \U+XXXX v retezcich.
;;; Funguje v accoreconsole (bez okna) i v beznem AutoCADu. Nepouziva vl-/vla- funkce
;;; (v accoreconsole nejsou), jen entmake a prikazy s podtrzitkem (_.PRIKAZ), ktere
;;; funguji v kazde jazykove verzi.

(setq vk:*chyby* nil vk:*S* 100.0 vk:*zdi* nil vk:*vyrezy* nil)

(if (not vk:*vystup*) (setq vk:*vystup* nil))
;;; vysledky jdou do konzole a (kroky MCP serveru) i do souboru v UTF-8
(defun vk:zapis (s) (if vk:*vystup* (write-line s vk:*vystup*)) (princ (strcat "\n" s)))
(defun vk:chyba (txt) (setq vk:*chyby* (cons txt vk:*chyby*)) (vk:zapis (strcat "VK|CHYBA|" txt)))
(defun vk:info (k v) (vk:zapis (strcat "VK|" k "|" (if (= (type v) 'STR) v (vl-princ-to-string v)))))

;;; bezi prikaz? (bit 1; bit 4 = bezi skript, ten se nepocita)
(defun vk:aktivni () (= 1 (logand 1 (getvar "CMDACTIVE"))))
(defun vk:pt (p) (list (float (car p)) (float (cadr p)) 0.0))
(defun vk:subst (k v l) (if (assoc k l) (subst (cons k v) (assoc k l) l) (append l (list (cons k v)))))

;;; entity vytvorene od znacky (entlast pred akci) dosud existujici
(defun vk:od-znacky (znacka / e r)
  (setq e (if znacka (entnext znacka) (entnext)) r nil)
  (while e (if (entget e) (setq r (cons e r))) (setq e (entnext e)))
  (reverse r))
(defun vk:ss (lst / s) (setq s (ssadd)) (foreach e lst (if (entget e) (ssadd e s))) s)

;;; ------------------------------------------------------------ nastaveni vykresu
(setq vk:*profil* '("CMDECHO" "OSMODE" "LWDISPLAY" "HPASSOC" "PEDITACCEPT" "ATTREQ" "ATTDIA" "FILEDIA" "EXPERT" "PICKSTYLE"
                    "HPGAPTOL" "HPISLANDDETECTION" "MIRRTEXT" "HPLAYER" "CLAYER"))
(defun vk:init (S)
  (setq vk:*S* (float S))
  ;; promenne prostredi uzivatele (ukladaji se do profilu) si zapamatovat a na konci vratit
  (if (not vk:*stare*) (setq vk:*stare* (mapcar '(lambda (v) (cons v (getvar v))) vk:*profil*)))
  (foreach p (list '("CMDECHO" 0) '("OSMODE" 0) '("INSUNITS" 4) '("MEASUREMENT" 1) '("LUNITS" 2) '("LUPREC" 0)
                   '("AUNITS" 0) '("AUPREC" 0) '("ANGBASE" 0.0) '("ANGDIR" 0) '("PSLTSCALE" 0) '("MSLTSCALE" 0) '("LWDISPLAY" 0)
                   '("HPASSOC" 1) '("DIMASSOC" 2) '("PEDITACCEPT" 1) '("ATTREQ" 1) '("ATTDIA" 0) '("FILEDIA" 0)
                   '("EXPERT" 5) '("PICKSTYLE" 1) '("HPGAPTOL" 0.0) '("HPISLANDDETECTION" 1) '("MIRRTEXT" 0))
    (if (getvar (car p)) (setvar (car p) (cadr p))))
  ;; typy car jsou v mm papiru: LTSCALE = meritko, PSLTSCALE 0 (ve vyrezu 1:S vyjde cara na papire spravne)
  (setvar "LTSCALE" vk:*S*)
  (setvar "CELTSCALE" 1.0)
  (setvar "HPSCALE" 1.0)
  (princ))

(defun vk:typcary (name desc pat / tot)
  (if (not (tblsearch "LTYPE" name))
    (progn
      (setq tot (apply '+ (mapcar 'abs pat)))
      (entmake (append (list '(0 . "LTYPE") '(100 . "AcDbSymbolTableRecord") '(100 . "AcDbLinetypeTableRecord")
                             (cons 2 name) '(70 . 0) (cons 3 desc) '(72 . 65) (cons 73 (length pat)) (cons 40 tot))
                       (apply 'append (mapcar '(lambda (x) (list (cons 49 (float x)) '(74 . 0))) pat))))))
  (princ))

(setq vk:*jen-nove* nil)
(defun vk:vrstva (name col lt lw plot desc / d e)
  (if (not (and vk:*jen-nove* (tblsearch "LAYER" name))) (vk:vrstva-nastav name col lt lw plot desc))
  (princ))
(defun vk:vrstva-nastav (name col lt lw plot desc / d e)
  (if (not (tblsearch "APPID" "AcAecLayerStandard")) (regapp "AcAecLayerStandard"))
  (if (or (null lt) (not (tblsearch "LTYPE" lt))) (setq lt "Continuous"))
  (setq d (list '(0 . "LAYER") '(100 . "AcDbSymbolTableRecord") '(100 . "AcDbLayerTableRecord") (cons 2 name) '(70 . 0)
                (cons 62 col) (cons 6 lt) (cons 290 (if plot 1 0)) (cons 370 lw)))
  (if (and desc (/= desc ""))
    (setq d (append d (list (list -3 (list "AcAecLayerStandard" '(1000 . "") (cons 1000 desc)))))))
  (if (tblsearch "LAYER" name)
    (progn
      (setq e (entget (tblobjname "LAYER" name)))
      (foreach k '(62 6 290 370) (setq e (vk:subst k (cdr (assoc k d)) e)))
      (entmod e))
    (entmake d))
  (princ))

(defun vk:styl-textu (name font)
  (if (not (tblsearch "STYLE" name))
    (entmake (list '(0 . "STYLE") '(100 . "AcDbSymbolTableRecord") '(100 . "AcDbTextStyleTableRecord") (cons 2 name) '(70 . 0)
                   '(40 . 0.0) '(41 . 1.0) '(50 . 0.0) '(71 . 0) '(42 . 2.5) (cons 3 font) '(4 . ""))))
  (setvar "TEXTSTYLE" name)
  (princ))

;;; kotovaci styl: velikosti v mm papiru, DIMSCALE = meritko
(defun vk:styl-kot (name txtstyle)
  (foreach p (list (list "DIMTXSTY" txtstyle) '("DIMTXT" 2.5) '("DIMASZ" 1.5) '("DIMBLK" "_ARCHTICK")
                   '("DIMEXE" 2.0) '("DIMEXO" 1.5) '("DIMGAP" 1.0) '("DIMTAD" 1) '("DIMJUST" 0) '("DIMTIH" 0) '("DIMTOH" 0)
                   '("DIMDEC" 0) '("DIMLUNIT" 2) '("DIMZIN" 8) '("DIMDSEP" ",") '("DIMTMOVE" 2) '("DIMLFAC" 1.0)
                   '("DIMCLRD" 256) '("DIMCLRE" 256) '("DIMCLRT" 256) '("DIMLWD" -1) '("DIMLWE" -1) '("DIMATFIT" 3) '("DIMTIX" 0))
    (setvar (car p) (cadr p)))
  (setvar "DIMSCALE" vk:*S*)
  ;; existujici styl: AutoCAD se pta na predefinovani jen kdyz se lisi (jinak by "_Y" byl neznamy prikaz)
  (command "_.-DIMSTYLE" "_S" name)
  (while (vk:aktivni) (command "_Y"))
  (princ))

;;; ------------------------------------------------------------ bloky
(defun vk:attdef (tag prompt deflt p h flags)
  (entmake (list '(0 . "ATTDEF") '(100 . "AcDbEntity") '(8 . "0") '(100 . "AcDbText") (cons 10 (vk:pt p)) (cons 40 (float h))
                 (cons 1 deflt) '(7 . "CZ") '(72 . 1) (cons 11 (vk:pt p)) '(100 . "AcDbAttributeDefinition") '(280 . 0)
                 (cons 3 prompt) (cons 2 tag) (cons 70 flags) '(74 . 2))))
(defun vk:bline (a b) (entmake (list '(0 . "LINE") '(8 . "0") '(62 . 0) (cons 10 (vk:pt a)) (cons 11 (vk:pt b)))))
(defun vk:blok-zacni (name attr) (entmake (list '(0 . "BLOCK") (cons 2 name) (cons 70 (if attr 2 0)) '(10 0.0 0.0 0.0))))
(defun vk:blok-konec () (entmake '((0 . "ENDBLK") (8 . "0"))))

;;; okno: lice zdi a dvojita cara skla; x podel zdi 0..w, y pres zed -t/2..t/2; atributy jen pro vypis (neviditelne)
(defun vk:blok-okno (name w tl / g)
  (if (not (tblsearch "BLOCK" name))
    (progn
      (setq g (min 40.0 (/ tl 6.0)))
      (vk:blok-zacni name T)
      (vk:bline (list 0 (/ tl 2.0)) (list w (/ tl 2.0)))
      (vk:bline (list 0 (/ tl -2.0)) (list w (/ tl -2.0)))
      (vk:bline (list 0 g) (list w g))
      (vk:bline (list 0 (- g)) (list w (- g)))
      (vk:attdef "OZNACENI" "Oznaceni okna" "" (list (/ w 2.0) 0) (* 1.8 vk:*S*) 1)
      (vk:attdef "SIRKA" "Sirka [mm]" "" (list (/ w 2.0) 0) (* 1.8 vk:*S*) 1)
      (vk:attdef "VYSKA" "Vyska [mm]" "" (list (/ w 2.0) 0) (* 1.8 vk:*S*) 1)
      (vk:attdef "PARAPET" "Parapet [mm]" "" (list (/ w 2.0) 0) (* 1.8 vk:*S*) 1)
      (vk:blok-konec)))
  name)

;;; okno s ramem: lice zdi, ram sirky rs se stredem v y = rp, pricky ramu rk od osteni (0 = bez pricek)
(defun vk:blok-okno-ram (name w tl rs rp rk / a b)
  (if (not (tblsearch "BLOCK" name))
    (progn
      (setq a (- rp (/ rs 2.0)) b (+ rp (/ rs 2.0)))
      (vk:blok-zacni name T)
      (vk:bline (list 0 (/ tl 2.0)) (list w (/ tl 2.0)))
      (vk:bline (list 0 (/ tl -2.0)) (list w (/ tl -2.0)))
      (vk:bline (list 0 a) (list w a))
      (vk:bline (list 0 b) (list w b))
      (if (> rk 0)
        (progn
          (vk:bline (list rk a) (list rk b))
          (vk:bline (list (- w rk) a) (list (- w rk) b))))
      (vk:attdef "OZNACENI" "Oznaceni okna" "" (list (/ w 2.0) 0) (* 1.8 vk:*S*) 1)
      (vk:attdef "SIRKA" "Sirka [mm]" "" (list (/ w 2.0) 0) (* 1.8 vk:*S*) 1)
      (vk:attdef "VYSKA" "Vyska [mm]" "" (list (/ w 2.0) 0) (* 1.8 vk:*S*) 1)
      (vk:attdef "PARAPET" "Parapet [mm]" "" (list (/ w 2.0) 0) (* 1.8 vk:*S*) 1)
      (vk:blok-konec)))
  name)

;;; dvere: pant v pocatku, kridlo po +y, oblouk otevirani z +x do +y
(defun vk:blok-dvere (name w)
  (if (not (tblsearch "BLOCK" name))
    (progn
      (vk:blok-zacni name T)
      (vk:bline '(0 0) (list 0 w))
      (entmake (list '(0 . "ARC") '(8 . "0") '(62 . 0) '(10 0.0 0.0 0.0) (cons 40 (float w)) '(50 . 0.0) (cons 51 (/ pi 2.0))))
      (vk:attdef "OZNACENI" "Oznaceni dveri" "" (list (/ w 2.0) (/ w 4.0)) (* 1.8 vk:*S*) 1)
      (vk:attdef "SIRKA" "Sirka [mm]" "" (list (/ w 2.0) (/ w 4.0)) (* 1.8 vk:*S*) 1)
      (vk:attdef "VYSKA" "Vyska [mm]" "" (list (/ w 2.0) (/ w 4.0)) (* 1.8 vk:*S*) 1)
      (vk:blok-konec)))
  name)

;;; popis mistnosti: cislo / nazev / plocha / podlaha (atributy, viditelne)
(defun vk:blok-mistnost (name / S)
  (setq S vk:*S*)
  (if (not (tblsearch "BLOCK" name))
    (progn
      (vk:blok-zacni name T)
      (vk:attdef "CISLO" "Cislo mistnosti" "" (list 0 (* 4.5 S)) (* 3.5 S) 0)
      (vk:attdef "NAZEV" "Nazev mistnosti" "" (list 0 (* 0.6 S)) (* 2.5 S) 0)
      (vk:attdef "PLOCHA" "Plocha" "" (list 0 (* -3.2 S)) (* 2.5 S) 0)
      (vk:attdef "PODLAHA" "Podlaha" "" (list 0 (* -6.6 S)) (* 2.0 S) 0)
      (vk:blok-konec)))
  name)

;;; znacka osy: krouzek s pismenem
(defun vk:blok-osa (name / S)
  (setq S vk:*S*)
  (if (not (tblsearch "BLOCK" name))
    (progn
      (vk:blok-zacni name T)
      (entmake (list '(0 . "CIRCLE") '(8 . "0") '(62 . 0) '(10 0.0 0.0 0.0) (cons 40 (* 4.0 S))))
      (vk:attdef "OZNACENI" "Oznaceni osy" "" '(0 0) (* 3.5 S) 0)
      (vk:blok-konec)))
  name)

;;; vlozeni bloku prikazem (atributy v poradi definice)
(defun vk:vloz (name layer p sx sy rot attrs / old e a)
  (setq old (getvar "CLAYER"))
  (setvar "CLAYER" layer)
  (apply 'command (append (list "_.-INSERT" name (vk:pt p) sx sy rot) attrs))
  (while (vk:aktivni) (command ""))
  (setvar "CLAYER" old)
  ;; atributy na hladinu bloku (ATTDEF jsou na hladine 0)
  (setq e (entlast) a (entnext e))
  (while (and a (= (cdr (assoc 0 (entget a))) "ATTRIB"))
    (entmod (vk:subst 8 layer (entget a)))
    (setq a (entnext a)))
  e)

;;; ------------------------------------------------------------ jednoduche prvky
(defun vk:cara (layer pts closed / d)
  (if (= (length pts) 2)
    (entmakex (list '(0 . "LINE") (cons 8 layer) (cons 10 (vk:pt (car pts))) (cons 11 (vk:pt (cadr pts)))))
    (entmakex (append (list '(0 . "LWPOLYLINE") '(100 . "AcDbEntity") (cons 8 layer) '(100 . "AcDbPolyline")
                            (cons 90 (length pts)) (cons 70 (if closed 1 0)))
                      (mapcar '(lambda (p) (list 10 (float (car p)) (float (cadr p)))) pts)))))

;;; text: zarovnani na stred (just 1 = stred, 0 = vlevo)
(defun vk:text (s p h rot layer just)
  (if (= just 0)
    (entmakex (list '(0 . "TEXT") (cons 8 layer) '(7 . "CZ") (cons 10 (vk:pt p)) (cons 40 (float h)) (cons 1 s)
                    (cons 50 (* pi (/ rot 180.0)))))
    (entmakex (list '(0 . "TEXT") (cons 8 layer) '(7 . "CZ") (cons 10 (vk:pt p)) (cons 11 (vk:pt p)) (cons 40 (float h))
                    (cons 1 s) (cons 50 (* pi (/ rot 180.0))) '(72 . 1) '(73 . 2)))))

;;; ------------------------------------------------------------ zdi
;;; (vk:zed skupina rohy) - jen zapamatuje obdelnik zdi; kresli se v (vk:zdi-vytvor)
(defun vk:zed (skup rohy) (setq vk:*zdi* (cons (cons skup rohy) vk:*zdi*)) (princ))
(defun vk:vyrez (rohy) (setq vk:*vyrezy* (cons rohy vk:*vyrezy*)) (princ))

(defun vk:pl-tmp (rohy) (vk:cara "0" rohy T))

;;; oblasti z obdelniku; vraci seznam REGION
(defun vk:oblasti (seznam / zn s)
  (if seznam
    (progn
      (setq zn (entlast) s (ssadd))
      (foreach r seznam (ssadd (vk:pl-tmp r) s))
      (command "_.REGION" s "")
      (vl-remove-if-not '(lambda (e) (= (cdr (assoc 0 (entget e))) "REGION")) (vk:od-znacky zn)))))

(defun vk:sjednot (regs)
  (cond ((null regs) nil)
        ((= (length regs) 1) (car regs))
        (T (command "_.UNION" (vk:ss regs) "") (car (vl-remove-if-not 'entget regs)))))

;;; skupiny: seznam (nazev vrstva-obrysu vrstva-srafy ((vzor meritko uhel) ...)) v poradi priority
(defun vk:zdi-vytvor (skupiny / hotove sk rects reg prev vyr zn ents pls n)
  (setq hotove nil n 0)
  (foreach sk skupiny
    (setq rects (mapcar 'cdr (vl-remove-if-not '(lambda (z) (= (car z) (car sk))) vk:*zdi*)))
    (if rects
      (progn
        (setq reg (vk:sjednot (vk:oblasti rects)))
        ;; odecist skupiny s vyssi prioritou (nosne zdi pred prickami)
        (if (and reg hotove)
          (progn
            (setq prev (vk:sjednot (vk:oblasti hotove)))
            (if prev (command "_.SUBTRACT" reg "" prev ""))))
        ;; odecist otvory
        (if (and reg (entget reg) vk:*vyrezy*)
          (progn
            (setq vyr (vk:sjednot (vk:oblasti vk:*vyrezy*)))
            (if vyr (command "_.SUBTRACT" reg "" vyr ""))))
        (setq hotove (append hotove rects))
        (if (and reg (entget reg))
          (progn
            (setq zn (entmakex '((0 . "POINT") (8 . "0") (10 0.0 0.0 0.0))))
            (command "_.EXPLODE" reg)
            (setq ents (vk:od-znacky zn))
            ;; vybuchnuta oblast muze dat dalsi oblasti (vice casti) - vybuchnout i ty
            (foreach e ents (if (= (cdr (assoc 0 (entget e))) "REGION") (command "_.EXPLODE" e)))
            (setq ents (vk:od-znacky zn))
            (command "_.PEDIT" "_M" (vk:ss ents) "" "_J" "0" "")
            (setq pls (vl-remove-if-not '(lambda (e) (member (cdr (assoc 0 (entget e))) '("LWPOLYLINE" "LINE" "ARC")))
                                        (vk:od-znacky zn)))
            (foreach e pls (entmod (vk:subst 8 (cadr sk) (entget e))))
            (entdel zn)
            (setq n (+ n (length pls)))
            (vk:srafa pls (caddr sk) (cadddr sk))
            (vk:info (strcat "ZDI_" (car sk)) (length pls)))))))
  (setq vk:*zdi* nil vk:*vyrezy* nil)
  n)

;;; asociativni srafa ze seznamu uzavrenych polylinii (ostrovy se poznaji samy)
(defun vk:srafa (pls layer vzory / old)
  (setq old (getvar "HPLAYER"))
  (setvar "HPLAYER" layer)
  (foreach v vzory
    (command "_.-HATCH" "_P" (car v) (rtos (* (cadr v) vk:*S*) 2 4) (rtos (caddr v) 2 2) "_S" (vk:ss pls) "" "")
    (while (vk:aktivni) (command "")))
  (setvar "HPLAYER" old)
  (princ))

;;; obecna srafa s obrysem (uzavrena polylinie na vrstve obrysu)
(defun vk:srafa-plocha (obrys layer-obrys layer vzory)
  (vk:srafa (list (vk:cara layer-obrys obrys T)) layer vzory))

;;; ------------------------------------------------------------ koty
;;; bod koty: kdyz lezi na koncovem bode / prusecniku kresby, pouzije se uchopeni -> asociativni kota
(defun vk:kbod (p / q)
  (setq p (vk:pt p))
;; jen presna shoda: uchopeni o zlomek mm vedle by kota merila jinou hodnotu, nez je zapsana (zapis 28)
  (cond ((and (setq q (osnap p "_end")) (< (distance p q) 0.01)) (list "_end" p))
        ((and (setq q (osnap p "_int")) (< (distance p q) 0.01)) (list "_int" p))
        (T (list "_non" p))))

;;; vrcholy skutecne nakreslene kresby (obrysy zdi, cary, osy) pro hledani pocatku pomocnych car
(setq vk:*vrcholy* nil vk:*poloha-textu* nil)
(defun vk:vrcholy-sestav (/ e d ty)
  (setq vk:*vrcholy* nil e (entnext))
  (while e
    (setq d (entget e) ty (cdr (assoc 0 d)))
    (if (and (/= (cdr (assoc 67 d)) 1) (not (member (cdr (assoc 8 d)) '("KOTY" "KONTROLA" "VYREZY" "TEXT" "KOTY_VYSKOVE" "OZNACENI"))))
      (cond ((= ty "LWPOLYLINE") (foreach p d (if (= (car p) 10) (setq vk:*vrcholy* (cons (cdr p) vk:*vrcholy*)))))
            ((= ty "LINE") (setq vk:*vrcholy* (cons (cdr (assoc 10 d)) (cons (cdr (assoc 11 d)) vk:*vrcholy*))))))
    (setq e (entnext e)))
  (length vk:*vrcholy*))
;;; bod p lezi na kotovaci care; najde vrchol kresby se stejnou souradnici podel koty nejblize care.
;;; Presna shoda (do 0,01 mm) ma prednost: kota pak meri presne zapsanou hodnotu a je asociativni.
;;; Vrchol do 3 mm vedle jen urci, kam az vede pomocna cara; souradnice podel koty zustane presna (zapis 28).
(defun vk:najdi (p smer cara / best bd a c t0 k)
  (setq bd 1e99 best nil t0 (if (= smer "H") (car p) (cadr p)))
  (foreach v vk:*vrcholy*
    (setq a (if (= smer "H") (car v) (cadr v)) c (if (= smer "H") (cadr v) (car v)))
    (if (<= (abs (- a t0)) 3.0)
      (progn
        (setq k (+ (abs (- c cara)) (if (<= (abs (- a t0)) 0.01) 0.0 1e9)))
        (if (< k bd) (setq bd k best v)))))
  (cond ((null best) p)
        ((= smer "H") (list t0 (cadr best)))
        (T (list (car best) t0))))

;;; posun textu koty (popisek bez kolize, zapis 28)
(defun vk:kota-text (d p)
  (command "_.DIMTEDIT" d (vk:pt p))
  (while (vk:aktivni) (command "")))

;;; retez kot: smer "H" / "V" / "A" (sikma), cara = y (H) / x (V) / odsazeni (A)
;;; hledat = T: body lezi na kotovaci care a pocatky pomocnych car se najdou na kresbe
(defun vk:kota-retez (body smer cara texty hledat / old p1 p2 loc zn dims i)
  (if (and hledat (/= smer "A"))
    (progn
      (if (not vk:*vrcholy*) (vk:vrcholy-sestav))
      (setq body (mapcar '(lambda (p) (vk:najdi p smer cara)) body))))
  (setq old (getvar "CLAYER"))
  (setvar "CLAYER" "KOTY")
  (setq p1 (vk:pt (car body)) p2 (vk:pt (cadr body)) zn (entlast))
  (cond ((= smer "H") (setq loc (list (/ (+ (car p1) (car p2)) 2.0) (float cara) 0.0)))
        ((= smer "V") (setq loc (list (float cara) (/ (+ (cadr p1) (cadr p2)) 2.0) 0.0)))
        (T (setq loc (polar (list (/ (+ (car p1) (car p2)) 2.0) (/ (+ (cadr p1) (cadr p2)) 2.0) 0.0)
                            (+ (angle p1 p2) (/ pi 2.0)) (float cara)))))
  (if (= smer "A")
    (apply 'command (append '("_.DIMALIGNED") (vk:kbod p1) (vk:kbod p2) (list "_non" loc)))
    (apply 'command (append '("_.DIMLINEAR") (vk:kbod p1) (vk:kbod p2) (list (if (= smer "H") "_H" "_V") "_non" loc))))
  (while (vk:aktivni) (command ""))
  (if (cddr body)
    (progn
      (apply 'command (cons "_.DIMCONTINUE" (apply 'append (mapcar 'vk:kbod (cddr body)))))
      (while (vk:aktivni) (command ""))))
  ;; prepis textu tam, kde je na papire napsano neco jineho nez skutecny rozmer
  (setq dims (vl-remove-if-not '(lambda (e) (= (cdr (assoc 0 (entget e))) "DIMENSION")) (vk:od-znacky zn)) i 0)
  (foreach d dims
    (if (and texty (nth i texty) (/= (nth i texty) ""))
      (entmod (vk:subst 1 (nth i texty) (entget d))))
    (if (and vk:*poloha-textu* (nth i vk:*poloha-textu*))
      (vk:kota-text d (nth i vk:*poloha-textu*)))
    (setq i (1+ i)))
  (setvar "CLAYER" old)
  (length dims))

;;; ------------------------------------------------------------ rozvrzeni a tisk
(defun vk:rozvrzeni-seznam (/ r)
  (foreach p (dictsearch (namedobjdict) "ACAD_LAYOUT")
    (if (and (= (car p) 3) (/= (strcase (cdr p)) "MODEL")) (setq r (cons (cdr p) r))))
  (reverse r))

;;; name, papir (kanonicky nazev media), sirka/vyska listu v mm, stred modelu, okno vyrezu na papire (x0 y0 x1 y1)
(defun vk:rozvrzeni (name media sw sh cx cy okno / los vp e d zn)
  (setq los (vk:rozvrzeni-seznam))
  (if (not (member name los)) (command "_.LAYOUT" "_R" (car los) name))
  (foreach l (vk:rozvrzeni-seznam) (if (/= l name) (command "_.LAYOUT" "_D" l)))
  (setvar "CTAB" name)
  ;; nastaveni stranky: DWG To PDF, ISO plny format, 1:1, monochrome.ctb, ulozit do rozvrzeni, netisknout
  (command "_.-PLOT" "_Y" "" "DWG To PDF.pc3" media "_M" "_L" "_N" "_L" "1:1" "0,0" "_Y" "monochrome.ctb" "_Y" "_N" "_N" "_N" "" "_Y" "_N")
  (while (vk:aktivni) (command ""))
  (command "_.PSPACE")
  ;; smazat vyrezy, ktere AutoCAD vytvori sam (krome hlavniho vyrezu papiru)
  (setq vp (ssget "_X" (list '(0 . "VIEWPORT") (cons 410 name))))
  (if vp (foreach e (vk:sslist vp) (if (/= (cdr (assoc 69 (entget e))) 1) (entdel e))))
  (setq zn (entlast))
  (setvar "CLAYER" "VYREZY")
  (command "_.MVIEW" (list (car okno) (cadr okno)) (list (caddr okno) (cadddr okno)))
  (setq e (entlast))
  (command "_.MSPACE")
  (command "_.ZOOM" "_C" (list (float cx) (float cy)) (strcat "1/" (rtos vk:*S* 2 0) "xp"))
  (command "_.PSPACE")
  (command "_.MVIEW" "_L" "_ON" e "")
  (while (vk:aktivni) (command ""))
  (setq d (entget e))
  (vk:info "VYREZ_MERITKO" (rtos (/ (cdr (assoc 45 d)) (cdr (assoc 41 d))) 2 3))
  (setvar "CLAYER" "0")
  (princ))

(defun vk:sslist (ss / i r) (setq i 0) (if ss (repeat (sslength ss) (setq r (cons (ssname ss i) r) i (1+ i)))) (reverse r))

;;; ramecek listu a razitko v papirovem prostoru (velikosti v mm papiru)
(defun vk:razitko (name sw sh pole / x0 y0 w h r y)
  (setvar "CLAYER" "RAZITKO")
  (vk:cara "RAZITKO" (list (list 20 5) (list (- sw 5) 5) (list (- sw 5) (- sh 5)) (list 20 (- sh 5))) T)
  (setq w 180.0 h (* 6.0 (length pole)) x0 (- sw 5 w) y0 5.0)
  (vk:cara "RAZITKO" (list (list x0 y0) (list (+ x0 w) y0) (list (+ x0 w) (+ y0 h)) (list x0 (+ y0 h))) T)
  (setq y (+ y0 h))
  (foreach r pole
    (setq y (- y 6.0))
    (vk:cara "RAZITKO" (list (list x0 y) (list (+ x0 w) y)) nil)
    (vk:text (car r) (list (+ x0 2) (+ y 2)) 1.8 0 "RAZITKO" 0)
    (vk:text (cadr r) (list (+ x0 42) (+ y 1.7)) 2.5 0 "RAZITKO" 0))
  (vk:cara "RAZITKO" (list (list (+ x0 40) y0) (list (+ x0 40) (+ y0 h))) nil)
  (princ))

;;; ------------------------------------------------------------ zaver
(defun vk:dokonci (cesta / )
  (setvar "CTAB" "Model")
  (setvar "CLAYER" "0")
  (command "_.ZOOM" "_E")
  (command "_.-PURGE" "_R" "*" "_N")
  (command "_.AUDIT" "_Y")
  (if cesta
    (progn
      (command "_.SAVEAS" "2018" cesta)
      (while (vk:aktivni) (command "_Y"))
      (vk:info "ULOZENO" cesta)))
  (vk:info "CHYB" (length vk:*chyby*))
  (foreach p vk:*stare* (if (cdr p) (vl-catch-all-apply 'setvar (list (car p) (cdr p)))))
  (setq vk:*stare* nil)
  (princ))

;;; ============================================================ kroky MCP serveru (zapis 35)
;;; Kazdy prvek modelu nese v XDATA aplikace VYKRESY skupinu (STAVBA = zdi, otvory, koty;
;;; PRVEK = osy, texty, mistnosti, srafy ...; LIST = razitko) a id z modelu (Z1, O3, K2 ...).
(defun vk:vystup-otevri (cesta) (setq vk:*vystup* (open cesta "w" "utf8")) (princ))
(defun vk:vystup-zavri () (if vk:*vystup* (progn (write-line "VK|KONEC|1" vk:*vystup*) (close vk:*vystup*) (setq vk:*vystup* nil))) (princ))

(defun vk:oznac (e skup id / d)
  (if (not (tblsearch "APPID" "VYKRESY")) (regapp "VYKRESY"))
  (setq d (entget e))
  (if d (entmod (append d (list (list -3 (list "VYKRESY" (cons 1000 skup) (cons 1000 id))))))))
(defun vk:oznac-od (zn skup id / n ty)
  (setq n 0)
  (foreach e (vk:od-znacky zn)
    (setq ty (cdr (assoc 0 (entget e))))
    (if (not (member ty '("ATTRIB" "SEQEND" "VERTEX")))
      (progn (vk:oznac e skup id) (setq n (1+ n)))))
  n)
;;; (skupina id) entity, nebo nil
(defun vk:znacka (e / x)
  (setq x (assoc -3 (entget e '("VYKRESY"))))
  (if x (mapcar 'cdr (cdr (cadr x)))))
;;; vsechny oznacene entity (skup nebo ids nil = libovolne)
(defun vk:oznacene (skup ids / e r z)
  (setq e (entnext) r nil)
  (while e
    (setq z (vk:znacka e))
    (if (and z (or (null skup) (= (car z) skup)) (or (null ids) (member (cadr z) ids))) (setq r (cons e r)))
    (setq e (entnext e)))
  (reverse r))
(defun vk:smaz-oznacene (skup ids / n)
  (setq n 0)
  (foreach e (vk:oznacene skup ids) (if (entget e) (progn (entdel e) (setq n (1+ n)))))
  n)

;;; zacatek a konec kroku: stejna nastaveni jako pri kresleni celeho vykresu, existujici hladiny se nemeni
(defun vk:krok-zacni (S)
  (setq vk:*chyby* nil vk:*zdi* nil vk:*vyrezy* nil vk:*vrcholy* nil vk:*poloha-textu* nil vk:*jen-nove* T)
  (if (/= (getvar "CTAB") "Model") (setvar "CTAB" "Model"))
  (vk:init S)
  (princ))
(defun vk:krok-konec ()
  (setvar "CLAYER" "0")
  (setq vk:*jen-nove* nil)
  (vk:info "CHYB" (length vk:*chyby*))
  (foreach p vk:*stare* (if (cdr p) (vl-catch-all-apply 'setvar (list (car p) (cdr p)))))
  (setq vk:*stare* nil)
  (princ))
(defun vk:uloz (cesta)
  (command "_.SAVEAS" "2018" cesta)
  (while (vk:aktivni) (command "_Y"))
  (vk:info "ULOZENO" cesta))

;;; natazeni krizovym oknem (jako STRETCH projektanta): vrcholy uvnitr okna se posunou o (dx dy),
;;; bloky s vkladacim bodem v okne se posunou cele; asociativni koty a srafy se prepocitaji samy
(defun vk:natahni (x0 y0 x1 y1 dx dy / m ss)
  (setq m (max 2000.0 (- x1 x0) (- y1 y0)))
  (command "_.ZOOM" "_W" (list (- x0 m) (- y0 m)) (list (+ x1 m) (+ y1 m)))
  (setq ss (ssget "_C" (list x1 y1) (list x0 y0)))
  (if ss
    (progn
      (command "_.STRETCH" "_C" (list x1 y1) (list x0 y0) "" "_non" '(0.0 0.0) "_non" (list (float dx) (float dy)))
      (while (vk:aktivni) (command ""))
      (vk:info "NATAZENO" (sslength ss)))
    (vk:chyba "v okne natazeni nic neni"))
  (princ))
;;; posun oznacenych entit danych typu (napr. popisy otvoru u posunute zdi)
(defun vk:posun-oznacene (ids typy dx dy / n)
  (setq n 0)
  (foreach e (vk:oznacene nil ids)
    (if (member (cdr (assoc 0 (entget e))) typy)
      (progn (command "_.MOVE" e "" "_non" '(0.0 0.0) "_non" (list (float dx) (float dy))) (setq n (1+ n)))))
  n)
;;; vymena bloku u vlozeni (podle id nebo puvodniho nazvu); atributy zustanou
(defun vk:vymen-blok (ids stary novy / n d e)
  (setq n 0)
  (if (not (tblsearch "BLOCK" novy)) (vk:chyba (strcat "blok neexistuje: " novy))
    (progn
      (setq e (entnext))
      (while e
        (setq d (entget e))
        (if (and (= (cdr (assoc 0 d)) "INSERT")
                 (or (and ids (member (cadr (vk:znacka e)) ids)) (and stary (= (strcase (cdr (assoc 2 d))) (strcase stary)))))
          (progn (entmod (vk:subst 2 novy d)) (entupd e) (setq n (1+ n))))
        (setq e (entnext e)))))
  (vk:info "VYMENENO" n)
  n)

;;; ------------------------------------------------------------ dotazy (radky VK|...|pole oddelena |)
(defun vk:rt (x) (rtos x 2 2))
(defun vk:bod (p) (strcat (vk:rt (car p)) "," (vk:rt (cadr p))))
(defun vk:dotaz-objekty (/ e d ty z xs ys ex)
  (setq e (entnext))
  (while e
    (setq d (entget e) ty (cdr (assoc 0 d)))
    (if (and (/= (cdr (assoc 67 d)) 1) (not (member ty '("ATTRIB" "SEQEND" "VERTEX"))))
      (progn
        (setq z (vk:znacka e) xs nil ys nil ex "")
        (foreach p d (if (and (member (car p) (if (= ty "HATCH") '(0) '(10 11 13 14))) (listp (cdr p)) (numberp (cadr p)))
                       (setq xs (cons (cadr p) xs) ys (cons (caddr p) ys))))
        (cond ((= ty "INSERT") (setq ex (cdr (assoc 2 d))))
              ((= ty "TEXT") (setq ex (cdr (assoc 1 d))))
              ((= ty "HATCH") (setq ex (strcat (cdr (assoc 2 d)) (if (= 1 (cdr (assoc 71 d))) " asoc" ""))))
              ((= ty "DIMENSION") (setq ex (vk:rt (cdr (assoc 42 d))))))
        (vk:zapis (strcat "VK|OBJ|" (cdr (assoc 5 d)) "|" ty "|" (cdr (assoc 8 d)) "|" (if z (car z) "") "|" (if z (cadr z) "") "|"
                          (if xs (strcat (vk:rt (apply 'min xs)) "," (vk:rt (apply 'min ys)) "," (vk:rt (apply 'max xs)) "," (vk:rt (apply 'max ys))) "")
                          "|" ex))))
    (setq e (entnext e)))
  (princ))
(defun vk:dotaz-hladiny (/ t0 n e d cnt a x)
  (setq cnt nil e (entnext))
  (while e (setq d (entget e))
    (if (not (member (cdr (assoc 0 d)) '("ATTRIB" "SEQEND" "VERTEX")))
      (setq cnt (if (setq a (assoc (cdr (assoc 8 d)) cnt)) (subst (cons (car a) (1+ (cdr a))) a cnt) (cons (cons (cdr (assoc 8 d)) 1) cnt))))
    (setq e (entnext e)))
  (setq t0 (tblnext "LAYER" T))
  (while t0
    (setq n (cdr (assoc 2 t0)) d (entget (tblobjname "LAYER" n) '("AcAecLayerStandard"))
          x (cadr (assoc -3 d)))
    (vk:zapis (strcat "VK|HLADINA|" n "|" (itoa (abs (cdr (assoc 62 t0)))) "|" (cdr (assoc 6 t0)) "|"
                      (itoa (if (assoc 370 d) (cdr (assoc 370 d)) -3)) "|" (if (= 0 (cdr (assoc 290 d))) "ne" "ano") "|"
                      (if (< (cdr (assoc 62 t0)) 0) "vyp" (if (= 1 (logand 1 (cdr (assoc 70 t0)))) "zmraz" "zap")) "|"
                      (itoa (if (setq a (assoc n cnt)) (cdr a) 0)) "|"
                      (if (and x (caddr x)) (cdr (caddr x)) "")))
    (setq t0 (tblnext "LAYER")))
  (princ))
(defun vk:dotaz-bloky (/ b n cnt e d a tags s)
  (setq cnt nil e (entnext))
  (while e (setq d (entget e))
    (if (= (cdr (assoc 0 d)) "INSERT")
      (setq cnt (if (setq a (assoc (cdr (assoc 2 d)) cnt)) (subst (cons (car a) (1+ (cdr a))) a cnt) (cons (cons (cdr (assoc 2 d)) 1) cnt))))
    (setq e (entnext e)))
  (setq b (tblnext "BLOCK" T))
  (while b
    (setq n (cdr (assoc 2 b)))
    (if (and (/= (substr n 1 1) "*") (= 0 (logand 4 (cdr (assoc 70 b)))))
      (progn
        (setq tags "" s (cdr (assoc -2 b)))
        (while s (setq d (entget s)) (if (= (cdr (assoc 0 d)) "ATTDEF") (setq tags (strcat tags (if (= tags "") "" ",") (cdr (assoc 2 d))))) (setq s (entnext s)))
        (vk:zapis (strcat "VK|BLOK|" n "|" (itoa (if (setq a (assoc n cnt)) (cdr a) 0)) "|" tags))))
    (setq b (tblnext "BLOCK")))
  (princ))
(defun vk:dotaz-koty (/ e d z)
  (setq e (entnext))
  (while e
    (setq d (entget e))
    (if (and (= (cdr (assoc 0 d)) "DIMENSION") (/= (cdr (assoc 67 d)) 1))
      (progn
        (setq z (vk:znacka e))
        (vk:zapis (strcat "VK|KOTA|" (cdr (assoc 5 d)) "|" (if z (cadr z) "") "|" (rtos (cdr (assoc 42 d)) 2 4) "|"
                          (if (assoc 1 d) (cdr (assoc 1 d)) "") "|"
                          (if (and (assoc 360 d) (dictsearch (cdr (assoc 360 d)) "ACAD_DIMASSOC")) "A" "-") "|"
                          (vk:bod (cdr (assoc 13 d))) "|" (vk:bod (cdr (assoc 14 d)))))))
    (setq e (entnext e)))
  (princ))
(defun vk:dotaz-rozsah ()
  (command "_.ZOOM" "_E")
  (vk:info "ROZSAH" (strcat (vk:bod (getvar "EXTMIN")) "," (vk:bod (getvar "EXTMAX")))))

;;; po smazani a znovu nakresleni rozvrzeni: razitko a stary vyrez pryc
(defun vk:smaz-list () (vk:smaz-oznacene "LIST" nil))
(setvar "USERS5" "vk:knihovna")
