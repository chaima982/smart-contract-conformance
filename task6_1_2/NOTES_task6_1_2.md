# Tâches 6.1 et 6.2 — origine des règles R1–R6 et contrôles du code Augur v1

Analyse faite le 17/12/2026.

## Sources lues
Le code a été lu sur Etherscan (`getsourcecode`, compilateur v0.4.20). Les adresses ont été résolues par le registre du Controller `0xb3337164E91B9F05C87C7662C7AC684E8e0ff3E7`, aux blocs 5 988 149 et 6 029 358. Les adresses sont identiques aux deux blocs. Scripts : `lookup.py` et `slots.py` (venv `approche3/.venv`), `fetch_src.py`. La clé est lue dans `approche3/.env` et n'est jamais affichée.

| Contrat | Adresse | Fichier |
|---|---|---|
| Augur | 0x75228DcE4D82566d93068A8D5d49435216551599 | deployed_sources/deployed_Augur.sol |
| CreateOrder | 0x7F27B0598949DbF9e539BBD217f15BF3F5E97999 | deployed_CreateOrder.sol |
| FillOrder | 0x39C230F89981274177E79708c921582Bd4BD0303 | deployed_FillOrder.sol |
| CancelOrder | 0x3448209268E97652Bb67Ea12777d4dfBa81e3Aaf | deployed_CancelOrder.sol |
| Orders (Delegator, clé « OrdersTarget ») | 0xd7a14019aeeBa25E676a1b596Bb19B6f37Db74d2 | deployed_Orders.sol |
| OrdersTarget (implémentation) | 0xd0BA8692Bc945eFE0638313CAB40aB8E4F83191A | deployed_OrdersTarget.sol |
| Trade | 0x24e2B1d415E6E0d04042eaa45Dc2A08FC33CA6Cd | deployed_Trade.sol |

## 6.1 — Origine des règles
`approche3/contraintes.txt` énonce les règles sans donner de source. Aucun document du projet ne les rattache au white paper ni à la documentation d'Augur. Le mémoire dit donc qu'elles ont été écrites à partir des déclarations d'événements du contrat `Augur` et du cycle de vie d'un ordre, puis confrontées au code déployé.

## 6.2 — Ce que le code impose
- Dans `Augur`, les fonctions `log*` ne font qu'émettre l'événement reçu, avec le modificateur `onlyWhitelistedCallers`.
- **R1** : aucune vérification du montant. `Order.create` ne vérifie que l'issue et le prix, et `Orders.saveOrder` ne contrôle pas le montant.
- **R2** : aucune vérification. `amountFilled = _amountFillerWants - restant` (`FillOrder.fillOrder`).
- **R3** : aucune vérification. Le remboursement est égal aux montants encore en séquestre (`CancelOrder.cancelOrder`).
- **R4** : `require(_orderData.orders.getAmount(getOrderId()) == 0)` dans `CreateOrder.createOrder`. La règle ne peut être contournée que par un ordre de montant 0, ou par un ordre identique recréé dans le même bloc après suppression : l'identifiant est le sha256 des paramètres et du numéro de bloc.
- **R5** : `Trade.create` lit le marché de l'ordre dans `Orders`. Pour un identifiant inconnu, c'est l'adresse 0, et l'appel externe échoue (revert).
- **R6** : `require(msg.sender == _orders.getOrderCreator(_orderId))`. Le créateur d'un ordre inconnu est l'adresse 0, donc l'appel échoue.
- Seul `Orders.saveOrder` écrit un nouvel ordre, et il émet `OrderCreated` dans le même appel.

Conclusion :
- R4–R6 sont imposées par le code. Ce sont des contrôles de cohérence de l'extraction et de la notion de cas.
- R1–R3 ne sont pas imposées par une vérification explicite.
- Limite : je n'ai pas testé si des appels de montant 0 passent réellement en pratique.
