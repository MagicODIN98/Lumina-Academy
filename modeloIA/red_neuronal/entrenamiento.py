import os
import re
import json
import random
import unicodedata
import torch
import torch.nn as nn
from torchvision import models
import pandas as pd
import joblib
from torch.utils.data import Dataset, DataLoader
from transformers import AutoTokenizer, AutoModel, get_linear_schedule_with_warmup
from sklearn.preprocessing import LabelEncoder
from sklearn.model_selection import StratifiedGroupKFold
from torchvision import transforms
from PIL import Image

SEED = 42
EPOCHS = 5
EPOCA_DESCONGELAR_BERT = 2     # BERT se descongela al terminar esta época (desde 0)
LR_BERT = 2e-5
LR_RESTO = 1e-4                # ResNet + capas de fusión / cabezas
WARMUP_RATIO = 0.1
MIN_EJEMPLOS_AREA = 5          # áreas con menos ejemplos no forman clase
IGNORAR = -100                 # etiqueta que CrossEntropyLoss no cuenta
PESO_DIFICULTAD, PESO_AREA = 0.2, 0.8

# Configuración de preprocesamiento de imagen para ResNet/ViT
transformaciones_imagen = transforms.Compose([
    transforms.Resize((224, 224)),
    transforms.ToTensor(),
    transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225])
])

class MultimodalExamDataset(Dataset):
    def __init__(self, data_list, tokenizer, transform=None):
        self.data = data_list
        self.tokenizer = tokenizer
        self.transform = transform

    def __len__(self):
        return len(self.data)

    def __getitem__(self, idx):
        item = self.data[idx]
        
        # 1. Procesar Texto
        encoding = self.tokenizer(
            item["pregunta"],
            truncation=True,
            padding='max_length',
            max_length=128,
            return_tensors="pt"
        )

        # 2. Procesar Imagen
        pixel_values = torch.zeros(3, 224, 224) # Imagen negra por defecto
        tiene_imagen = 0
        
        ruta_img = item.get("imagen")
        if ruta_img and os.path.exists(ruta_img):
            try:
                img = Image.open(ruta_img).convert("RGB")
                if self.transform:
                    pixel_values = self.transform(img)
                tiene_imagen = 1
            except Exception as e:
                print(f"Error cargando imagen {ruta_img}: {e}")

        return {
            "input_ids": encoding["input_ids"].squeeze(),
            "attention_mask": encoding["attention_mask"].squeeze(),
            "pixel_values": pixel_values,
            "tiene_imagen": torch.tensor(tiene_imagen, dtype=torch.float),
            "dificultad": torch.tensor(float(item.get("dificultad", 0.5)), dtype=torch.float),
            "area": torch.tensor(item.get("area_label", 0), dtype=torch.long)
        }

class MultimodalExamModel(nn.Module):
    def __init__(self, num_areas, model_name="dccuchile/bert-base-spanish-wwm-uncased"):
        super().__init__()
        # Texto
        self.bert = AutoModel.from_pretrained(model_name)
        
        # Imagen
        resnet = models.resnet18(weights=models.ResNet18_Weights.DEFAULT)
        self.visual_encoder = nn.Sequential(*list(resnet.children())[:-1])
        
        # Fusión y Salidas (BERT 768 + ResNet 512 = 1280)
        self.fusion = nn.Sequential(
            nn.Linear(768 + 512, 512),
            nn.ReLU(),
            nn.Dropout(0.3)
        )
        
        self.dificultad = nn.Linear(512, 1)
        self.area = nn.Linear(512, num_areas)

    def forward(self, input_ids, attention_mask, pixel_values):
        # Texto
        text_outputs = self.bert(input_ids=input_ids, attention_mask=attention_mask)
        text_features = text_outputs.last_hidden_state[:, 0]
        
        # Imagen
        image_features = self.visual_encoder(pixel_values)
        image_features = image_features.view(image_features.size(0), -1)
            
        # Fusionar
        combined = torch.cat((text_features, image_features), dim=1)
        x = torch.relu(self.fusion(combined))
        
        dificultad = self.dificultad(x).view(-1)
        area = self.area(x)
        return dificultad, area

def _clave_texto(texto):
    s = unicodedata.normalize("NFKD", str(texto).lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _grupo(fila):
    """Preguntas de una misma imagen o con el mismo texto van siempre juntas."""
    for col in ("imagen_path", "imagen"):
        v = fila.get(col)
        if isinstance(v, str) and v:
            return v
    return _clave_texto(fila["pregunta"])


def dividir_train_val(df, n_folds=5):
    """~20 % para validación, estratificado por área y sin separar repetidas."""
    grupos = df.apply(_grupo, axis=1)
    sgkf = StratifiedGroupKFold(n_splits=n_folds, shuffle=True, random_state=SEED)
    idx_train, idx_val = next(sgkf.split(df, df["area_label"], groups=grupos))
    return df.iloc[idx_train], df.iloc[idx_val]


def entrenar():
    random.seed(SEED)
    torch.manual_seed(SEED)
    # Leer JSON
    with open("modeloIA/dataset/dataset.json", "r", encoding="utf-8") as f:
        data = json.load(f)
    df = pd.DataFrame(data)

    df["opciones_str"] = df["opciones"].apply(lambda x: " ".join(x) if isinstance(x, list) else str(x))
    df["texto"] = df["pregunta"] + " " + df["opciones_str"]
    df["dificultad"] = df["dificultad"].astype(float).clip(0, 1)

    # Áreas vacías o con pocos ejemplos no son una clase: quedan en IGNORAR
    # y la loss no las cuenta (antes todas caían en "DESCONOCIDA").
    # Conviene correr limpiar_dataset.py antes de entrenar.
    conteo = df["area"].value_counts()
    le_area = LabelEncoder().fit(sorted(conteo[conteo >= MIN_EJEMPLOS_AREA].index))
    indice = {a: i for i, a in enumerate(le_area.classes_)}
    df["area_label"] = df["area"].map(indice).fillna(IGNORAR).astype(int)

    print("Áreas detectadas:", le_area.classes_.tolist())
    print(f"Preguntas sin área usable (ignoradas en la loss): {(df['area_label'] == IGNORAR).sum()}")

    train_df, val_df = dividir_train_val(df)
    print(f"Train: {len(train_df)} | Val: {len(val_df)}")
    tokenizer = AutoTokenizer.from_pretrained("dccuchile/bert-base-spanish-wwm-uncased")

    train_dataset = MultimodalExamDataset(train_df.to_dict(orient="records"), tokenizer, transform=transformaciones_imagen)
    val_dataset = MultimodalExamDataset(val_df.to_dict(orient="records"), tokenizer, transform=transformaciones_imagen)
    
    train_loader = DataLoader(train_dataset, batch_size=8, shuffle=True)
    val_loader = DataLoader(val_dataset, batch_size=8)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    
    # Llamar a clase Multimodal
    model = MultimodalExamModel(num_areas=len(le_area.classes_)).to(device)

    for param in model.bert.parameters():
        param.requires_grad = False

    # Dos grupos desde el inicio: al descongelar BERT solo cambia requires_grad,
    # así el optimizador y el scheduler siguen siendo los mismos todo el entrenamiento.
    optimizer = torch.optim.AdamW([
        {"params": model.bert.parameters(), "lr": LR_BERT},
        {"params": [p for n, p in model.named_parameters() if not n.startswith("bert.")],
         "lr": LR_RESTO},
    ])
    total_steps = len(train_loader) * EPOCHS
    scheduler = get_linear_schedule_with_warmup(
        optimizer, num_warmup_steps=int(total_steps * WARMUP_RATIO), num_training_steps=total_steps
    )

    loss_mse = nn.MSELoss()
    loss_ce = nn.CrossEntropyLoss(ignore_index=IGNORAR)

    def loss_area(pred, real):
        if (real == IGNORAR).all():      # lote sin etiquetas: evita loss = NaN
            return pred.sum() * 0.0
        return loss_ce(pred, real)

    mejor_val_loss = float("inf")

    for epoch in range(EPOCHS):
        model.train()
        total_loss = 0

        # Extraemos todos los datos del batch, incluyendo las imágenes (pixel_values)
        for batch in train_loader:
            input_ids = batch["input_ids"].to(device)
            attention_mask = batch["attention_mask"].to(device)
            pixel_values = batch["pixel_values"].to(device)
            dificultad_real = batch["dificultad"].to(device)
            area_real = batch["area"].to(device)

            optimizer.zero_grad()
            
            # Pasar los 3 argumentos al modelo en entrenamiento
            dificultad_pred, area_pred = model(input_ids, attention_mask, pixel_values)

            loss = (
                PESO_DIFICULTAD * loss_mse(dificultad_pred, dificultad_real) +
                PESO_AREA * loss_area(area_pred, area_real)
            )

            loss.backward()
            optimizer.step()
            scheduler.step()
            total_loss += loss.item()

        print(f"\nEpoch {epoch+1} Train Loss: {total_loss/len(train_loader):.4f}")

        # Validación
        model.eval()
        val_loss, correct_area, total_area = 0, 0, 0

        with torch.no_grad():
            for batch in val_loader:
                input_ids = batch["input_ids"].to(device)
                attention_mask = batch["attention_mask"].to(device)
                pixel_values = batch['pixel_values'].to(device)
                dificultad_real = batch["dificultad"].to(device)
                area_real = batch["area"].to(device)

                # Pasamos los 3 argumentos al modelo en validación
                dificultad_pred, area_pred = model(input_ids, attention_mask, pixel_values)

                loss = (
                    PESO_DIFICULTAD * loss_mse(dificultad_pred, dificultad_real) +
                    PESO_AREA * loss_area(area_pred, area_real)
                )
                val_loss += loss.item()

                con_area = area_real != IGNORAR
                preds_area = torch.argmax(area_pred, dim=1)
                correct_area += (preds_area[con_area] == area_real[con_area]).sum().item()
                total_area += con_area.sum().item()

        val_loss /= len(val_loader)
        print(f"Epoch {epoch+1} Val Loss: {val_loss:.4f}")
        print(f"Accuracy Área: {correct_area/max(total_area, 1):.2%} ({total_area} preguntas con área)")

        if val_loss < mejor_val_loss:
            mejor_val_loss = val_loss
            torch.save(model.state_dict(), "modeloIA/modelo.pth")
            print("💾 Mejor modelo hasta ahora guardado")

        if epoch == EPOCA_DESCONGELAR_BERT:
            print("🔓 Descongelando BERT...")
            for param in model.bert.parameters():
                param.requires_grad = True

    joblib.dump(le_area, "modeloIA/label_encoder_area.pkl")
    print("\nModelo entrenado y guardado 🚀")

if __name__ == "__main__":
    entrenar()