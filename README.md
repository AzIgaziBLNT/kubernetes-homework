# Kubernetes kétszintű webapp

## 1. Rövid áttekintés

A projekt egy kétszintű, felhőnatív webappot valósít meg Kubernetes környezetben, Helm alapú telepítéssel és HPA-val.
Komponensek:
* **Nginx frontend**: Statikus HTML oldalt szolgál ki, és reverse proxyként továbbítja az API hívásokat a Python backend felé. A konfigurációt és a HTML fájlt ConfigMap biztosítja.
* **Python backend**: Flask alapú HTTP API (`/api/message`, `/api/info`, `/api/compute`, `/health`), amely terhelést generáló számításokat (prímszám-számolás) végez és JSON választ ad. Kezdetben 2 replikával fut, a HPA 2 és 5 replika között skálázza.
* **Python load generator**: Ugyanazt a Docker image-et használja, mint a backend, de `APP_MODE=load-generator` üzemmódban. ConfigMap-ből vezérelve küld párhuzamos kéréseket a backend Service-re.

---

## 2. Architektúra

Az összes komponens az `fndcvh` névtérben fut. A belső kommunikáció a `python-backend` ClusterIP Service DNS-nevén keresztül történik, a külső elérés az `nginx-frontend` NodePort Service-en át érhető el.

```text
Browser / HTTP Client
        |
        v (NodePort: 30333)
Nginx Frontend (Deployment: 1 replika, ConfigMap)
        |
        v (ClusterIP DNS: http://python-backend:12121)
Python Backend (Deployment: 2-5 replika, HPA)
        ^
        | (ClusterIP DNS: http://python-backend:12121)
Python Load Generator (Deployment: 1 replika, ConfigMap)
```

---

## 3. Docker image létrehozása

A Python backend és a load generator közös Docker image-et használ (`blnt04/kubernetes-homework-python-app`). Az üzemmódot az `APP_MODE` környezeti változó választja ki (`server` vagy `load-generator`).

Image buildelése és feltöltése Docker Hubra:

```
cd python-app
docker build --platform linux/amd64 -t blnt04/kubernetes-homework-python-app:1.0 .
docker push blnt04/kubernetes-homework-python-app:1.0
```

A rolling update kísérlethez (v2.0):

```
docker build --platform linux/amd64 -t blnt04/kubernetes-homework-python-app:2.0 .
docker push blnt04/kubernetes-homework-python-app:2.0
```

---

## 4. Kubernetes deployment

A Helm csomagolás előtt az alkalmazás önálló YAML manifestekkel (`k8s/`) lett telepítve az `fndcvh` névtérbe:

```
kubectl create namespace fndcvh
kubectl apply -f k8s/
kubectl get all -n fndcvh
kubectl get hpa -n fndcvh
```

---

## 5. Load generálás

A `python-load-generator` paraméterei a `load-generator-config` ConfigMap-ben találhatók:
* `BACKEND_URL`: a python backend belső Service címe (`http://python-backend:12121`).
* `REQUEST_INTERVAL`: két kéréscsomag közötti várakozási idő másodpercben.
* `COMPUTE_DURATION`: egy `/api/compute` számítás időtartama másodpercben (max. 15s).
* `CONCURRENT_REQUESTS`: egyszerre küldött párhuzamos kérések száma csomagonként.

ConfigMap módosítása után a Deployment újraindítása szükséges:

```
kubectl apply -f k8s/load-generator-configmap.yaml
kubectl rollout restart deployment/python-load-generator -n fndcvh
```

Tesztelt terhelési szintek:
* Alacsony terhelés: `REQUEST_INTERVAL=10`, `COMPUTE_DURATION=1`, `CONCURRENT_REQUESTS=1`
* Közepes terhelés: `REQUEST_INTERVAL=1`, `COMPUTE_DURATION=5`, `CONCURRENT_REQUESTS=3`
* Magas terhelés: `REQUEST_INTERVAL=1`, `COMPUTE_DURATION=10`, `CONCURRENT_REQUESTS=10`

---

## 6. Resource management

Erőforrás-beállítások komponensenként:

| Komponens | CPU request | CPU limit | Memory request | Memory limit |
| :--- | :--- | :--- | :--- | :--- |
| Python backend | `100m` | `500m` | `128Mi` | `256Mi` |
| Nginx frontend | `50m` | `250m` | `64Mi` | `128Mi` |
| Load generator | `50m` | `200m` | `64Mi` | `128Mi` |

* CPU request vs. limit: A *request* az ütemezéskor garantált minimális CPU-kapacitás, a *limit* pedig a konténer által legfeljebb felhasználható felső határ.
* CPU limit túllépése: A konténer nem áll le, a kernel CFS throttlinggal visszafogja a CPU-idejét.
* Memória limit túllépése: A kubelet/OS leállítja a konténert (`OOMKilled`), majd a Deployment újraindítja.
* CPU request szerepe a HPA-nál**: A HPA a százalékos kihasználtságot a tényleges CPU-használat és a CPU request arányából számítja (`tényleges / request`).
* Legnagyobb CPU-fogyasztó: Nagy terhelésnél a `python-backend` fogyasztja a legtöbb CPU-t a prímszám-számítás miatt.

---

## 7. HPA

A `python-hpa` (`autoscaling/v2`) a `python-backend` Deploymentet skálázza:
* Min. replika: 2
* Max. replika: 5
* Cél CPU-kihasználtság: 50% (a `100m` requesthez képest kb 50m átlagfogyasztás Podonként)

Ellenőrző parancsok:

```
kubectl get hpa -n fndcvh -w
kubectl top pods -n fndcvh
kubectl describe hpa python-hpa -n fndcvh
```

---

## 8. Fault tolerance

* Deployment: deklaratív módon kezeli a ReplicaSeteket, biztosítja a rolling update-et és a kívánt állapot fenntartását.
* ReplicaSet: garantálja, hogy a megadott számú azonos Pod mindig fusson.
* Service: stabil DNS-nevet és terheléselosztást ad a változó Podok elé.
* Pod törlés hatása: a törölt Podot a ReplicaSet azonnal pótolja, a Service pedig csak az egészséges (`/health`) Podokra küld forgalmat, ezért az alkalmazás nem áll le tartósan.
* HPA viselkedése Pod törléskor: a HPA célreplikaszámát a CPU-metrika határozza meg, így egy Pod törlésekor a ReplicaSet helyreállítja a korábbi replikaszámot.

---

## 9. Helm

A teljes alkalmazás a `helm/webapp` chartban van csomagolva. Minden lényeges paraméter a `values.yaml` fájlból beállítható.

Ellenőrzés és telepítés / frissítés:

```
helm lint ./helm/webapp
helm template fndcvh ./helm/webapp --namespace fndcvh
./deploy.sh
helm list -n fndcvh
helm status fndcvh -n fndcvh
helm get values fndcvh -n fndcvh
```

Eltávolítás:

```
helm uninstall fndcvh -n fndcvh
```

A `helm uninstall` eltávolítja a chart által telepített összes erőforrást (Deploymentek, Service-ek, ConfigMapek, HPA), de a `--create-namespace` kapcsolóval létrehozott `fndcvh` névteret meghagyja.

---

## 10. Teszteredmények

#### Működő Nginx frontend  
   ![](screenshots/01.png)

#### Sikeres kommunikáció a Python backenddel (`/api/message`)  
   ![](screenshots/02.png)

#### Több eltérő Python backend hostname (`/api/info` többszöri hívása)  
   ![](screenshots/03.png)

#### CPU-fogyasztás terhelésgenerálás közben (`kubectl top pods`)  
   ![](screenshots/04.png)

#### HPA felskálázás 2-ről több replikára  
   ![](screenshots/05.png)

#### HPA visszaskálázás 2 replikára  
   ![](screenshots/06.png)

#### Helm telepítés és frissítés (`./deploy.sh`, `helm list`, `helm status`)  
   ![](screenshots/07.png)

#### `/api/compute` számítás eredménye  
   ![](screenshots/08.png)

#### Kezdeti 2 Python replika (`kubectl get all`)  
   ![](screenshots/09.png)


#### Python, Nginx Pod törlése és automatikus pótlása  
    ![](screenshots/11.png)

#### Python rolling update  
    ![](screenshots/14.png)

#### Helm lint kimenet  
    ![](screenshots/15.png)

#### Helm uninstall eredménye  
    ![](screenshots/16.png)