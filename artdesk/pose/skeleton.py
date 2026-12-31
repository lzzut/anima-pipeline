import base64
import json
import zipfile
import hashlib
import io
import math
from PIL import Image, ImageDraw

NODE = "TextEncodeMOSSImageEdit"
WEIGHT = "ArtDeskPose/moss_image_sft_pose_control_lora.safetensors"
ADAPTERS = {
    "moss_pose_lora": {
        "title": "MOSS 姿态 LoRA",
        "routes": ("moss_anima29", "moss_anima38", "moss-gem", "moss-krea", "moss_anima_base"),
        "stage": "moss",
        "resource_kind": "loras",
        "default_weight": WEIGHT,
        "sizes": ("768x1024",),
    },
    "controlnet_openpose": {
        "title": "SDXL OpenPose ControlNet",
        "routes": ("nova_xl", "animagine_xl"),
        "stage": "sdxl",
        "resource_kind": "controlnet",
        "default_weight": "OpenPoseXL2.safetensors",
        "sizes": ("896x1152", "768x1024"),
    },
    "anima_lllite_pose": {
        "title": "Anima LLLite 姿态补丁",
        "routes": ("api", "anima_flow", "anima29_krea"),
        "stage": "anima29",
        "resource_kind": "model_patches",
        "default_weight": "anima-lllite-pose-1.safetensors",
        "sizes": ("768x1024",),
    },
}
EDGES = ((1,2),(1,5),(2,3),(3,4),(5,6),(6,7),(1,8),(8,9),(9,10),(1,11),(11,12),(12,13),(1,0),(0,14),(14,16),(0,15),(15,17))
COLORS = [(255,0,0),(255,85,0),(255,170,0),(255,255,0),(170,255,0),(85,255,0),
          (0,255,0),(0,255,85),(0,255,170),(0,255,255),(0,170,255),(0,85,255),
          (0,0,255),(85,0,255),(170,0,255),(255,0,255),(255,0,170),(255,0,85)]
BODY = [[50,13],[50,21],[40,22],[37,35],[39,46],[60,22],[63,35],[62,46],
        [44,49],[44,69],[42,89],[56,49],[57,69],[60,89],[48,12],[52,12],[45,13],[55,13]]
PRESETS = {
    "standing": {},
    "waving": {3:[29,31],4:[26,18]},
    "wave_right": {4:[38,46],6:[71,31],7:[74,18],9:[43,69],10:[40,89],12:[56,69],13:[58,89]},
    "turn": dict(enumerate([[46,18],[49,29],[40,31],[38,52],[40,71],[60,28],[65,50],[67,70],
                            [44,69],[43,94],[39,124],[58,68],[59,95],[56,122],[44,17],[48,17],[42,18],[52,17]]))
}
STRENGTH = {"group": 1.0, "pair": 1.0, "standing": 1.0, "waving": 1.0, "wave_right": 1.0, "turn": 0.72}


def preset(name):
    return [list(PRESETS[name].get(index, point)) for index, point in enumerate(BODY)]


def adapter_for(route_id):
    for adapter_id, spec in ADAPTERS.items():
        if route_id in spec["routes"]:
            return adapter_id, spec
    return None, None


def supported_routes():
    return tuple(route for spec in ADAPTERS.values() for route in spec["routes"])


def _combo_options(field):
    if not isinstance(field, (list, tuple)) or not field:
        return []
    if isinstance(field[0], list):
        return [str(item) for item in field[0]]
    if len(field) > 1 and isinstance(field[1], dict) and isinstance(field[1].get("options"), list):
        return [str(item) for item in field[1]["options"]]
    return []


def _node_choices(info, node_name, field_name):
    if not isinstance(info, dict) or node_name not in info:
        return []
    return _combo_options(info[node_name].get("input", {}).get("required", {}).get(field_name))


def detect_weights(info, adapter_id):
    if not isinstance(info, dict) or adapter_id == "personal_slot":
        return []
    if adapter_id == "moss_pose_lora":
        choices = _node_choices(info, "LoraLoaderModelOnly", "lora_name")
        found = []
        for path in choices:
            if path.replace("\\", "/") == WEIGHT:
                found.append(path)
        for path in choices:
            low = path.replace("\\", "/").lower()
            if "moss" in low and "pose" in low and path not in found:
                found.append(path)
        return found
    if adapter_id == "controlnet_openpose":
        choices = _node_choices(info, "ControlNetLoader", "control_net_name")
        buckets = ([], [], [], [])
        for path in choices:
            low = path.replace("\\", "/").lower()
            name = low.rsplit("/", 1)[-1]
            if name == "openposexl2.safetensors":
                buckets[0].append(path)
            elif "openpose" in low and not any(tag in low for tag in ("sd15", "flux", "anima")):
                buckets[1].append(path)
            elif "pose" in low and "xl" in low and not any(tag in low for tag in ("anima", "lllite")):
                buckets[2].append(path)
            elif "union" in low and "xl" in low:
                buckets[3].append(path)
        found = []
        for group in buckets:
            for path in group:
                if path not in found:
                    found.append(path)
        return found
    if adapter_id == "anima_lllite_pose":
        choices = _node_choices(info, "ModelPatchLoader", "name")
        return [path for path in choices
                if "pose" in path.replace("\\", "/").lower()
                and any(tag in path.replace("\\", "/").lower() for tag in ("lllite", "anima"))]
    return []


def pick_weight(info, adapter_id):
    weights = detect_weights(info, adapter_id)
    if weights:
        return weights[0]
    return ADAPTERS[adapter_id]["default_weight"]


def availability(info, route_id="moss_anima29", *, adapter=None, weight=None):
    if not info:
        return "请先连接本机 ComfyUI"
    adapter_id = adapter or adapter_for(route_id)[0]
    if adapter_id == "personal_slot":
        return "" if "LoadImage" in info else "缺少节点：LoadImage"
    if adapter_id not in ADAPTERS:
        return "当前路线未配置内置骨架适配器；可切换 MOSS / SDXL / Anima 路线，或在「我的工作流」绑定 LoadImage 槽位"
    wanted = weight.replace("\\", "/") if isinstance(weight, str) and weight.strip() else ""
    if adapter_id == "moss_pose_lora":
        for name in (NODE, "LoadImage", "KSampler", "LoraLoaderModelOnly"):
            if name not in info:
                return "缺少节点：" + name
        required = info[NODE]["input"]["required"]
        if not required.get("images") or required["images"][0] != "COMFY_AUTOGROW_V3":
            return "请更新 ComfyUI 的 MOSS 图像编辑节点"
        choices = {path.replace("\\", "/") for path in _node_choices(info, "LoraLoaderModelOnly", "lora_name")}
        if wanted:
            return "" if wanted in choices else "缺少 MOSS 姿态权重，请按下方路径安装后刷新环境"
        return "" if detect_weights(info, adapter_id) else "缺少 MOSS 姿态权重，请按下方路径安装后刷新环境"
    if adapter_id == "controlnet_openpose":
        for name in ("ControlNetLoader", "ControlNetApplyAdvanced", "LoadImage", "KSampler"):
            if name not in info:
                return "缺少节点：" + name
        choices = {path.replace("\\", "/") for path in _node_choices(info, "ControlNetLoader", "control_net_name")}
        if wanted:
            return "" if wanted in choices else "缺少 SDXL OpenPose ControlNet，请将 OpenPoseXL2.safetensors 放入 models/controlnet 后刷新环境"
        return "" if detect_weights(info, adapter_id) else "缺少 SDXL OpenPose ControlNet，请将 OpenPoseXL2.safetensors 放入 models/controlnet 后刷新环境"
    for name in ("ModelPatchLoader", "AnimaLLLiteApply", "LoadImage"):
        if name not in info:
            return "缺少节点：" + name
    if "KSampler" not in info and "AnimaFlowCorrectiveSampler" not in info:
        return "缺少节点：KSampler"
    choices = {path.replace("\\", "/") for path in _node_choices(info, "ModelPatchLoader", "name")}
    if wanted:
        if wanted in choices:
            return ""
    elif detect_weights(info, adapter_id):
        return ""
    cn_choices = _node_choices(info, "ControlNetLoader", "control_net_name")
    if any("lllite" in path.replace("\\", "/").lower() and "pose" in path.replace("\\", "/").lower() for path in cn_choices):
        return "检测到 Anima LLLite 姿态补丁位于 models/controlnet，请复制到 models/model_patches 后刷新环境"
    return "缺少 Anima LLLite 姿态补丁，请将 anima-lllite-pose-*.safetensors 放入 models/model_patches 后刷新环境"


def route_adapters(info):
    out = {}
    for route_id in supported_routes():
        adapter_id, spec = adapter_for(route_id)
        weights = detect_weights(info, adapter_id)
        issue = availability(info, route_id, adapter=adapter_id)
        out[route_id] = {
            "adapter": adapter_id,
            "title": spec["title"],
            "max_people": MAX_ACTORS if route_id == "moss_anima29" else 1,
            "sizes": list(spec["sizes"]),
            "weights": weights,
            "default_weight": weights[0] if weights else spec["default_weight"],
            "issue": issue,
            "ready": not issue,
        }
    return out


def _project(form, raw, name):
    if set(raw)!={"preset","rig","yaw","pitch"}:
        raise ValueError("请重设三维姿势")
    yaw,pitch,rig=raw["yaw"],raw["pitch"],raw["rig"]
    if (type(yaw) not in (int,float) or type(pitch) not in (int,float)
            or not -180<=yaw<=180 or not -40<=pitch<=40):
        raise ValueError("三维视角超出范围")
    if not isinstance(rig,list) or len(rig)!=18:
        raise ValueError("三维骨架关键点数量错误")
    original=preset(name)
    base=[[left*.75,top,0] for left,top in original]
    for index,point in enumerate(rig):
        if not isinstance(point,list) or len(point)!=3 or any(type(value) not in (float,int) or not -160<=value<=160 for value in point):
            raise ValueError("三维关节位置无效")
        if index not in (0,2,3,4,5,6,7,8,9,10,11,12,13) and math.dist(point,base[index])>.01:
            raise ValueError("请保留躯干支点")
        if index in (0,2,5,8,11) and math.dist(point,base[index])>4.51:
            raise ValueError("头肩或髋部偏移过大")
    for first,last in EDGES[:13]:
        ratio=math.dist(rig[first],rig[last])/math.dist(base[first],base[last])
        if not .72<=ratio<=1.28:
            raise ValueError("骨架比例不自然，请重置姿势")
    angle=math.radians(yaw)
    tilt=math.radians(pitch)
    def project(point):
        left,top,depth=point[0]-37.5,point[1]-50,point[2]
        across=left*math.cos(angle)+depth*math.sin(angle)
        front=depth*math.cos(angle)-left*math.sin(angle)
        vertical=top*math.cos(tilt)-front*math.sin(tilt)
        distance=front*math.cos(tilt)+top*math.sin(tilt)
        zoom=220/(220-distance)
        return [round(50+across*zoom/.75,4),round(50+vertical*zoom,4)]
    points=[project(point) for point in rig]
    for index in range(14,18):
        marker=[rig[index][axis]+rig[0][axis]-base[0][axis] for axis in range(3)]
        points[index]=project(marker)
    hidden=[]
    if abs(yaw)>=125:
        hidden=[14,15,16,17]
    elif abs(yaw)>=65:
        hidden=[15,17] if yaw>0 else [14,16]
    for index in hidden:
        points[index]=None
    for index,point in enumerate(points[:14]):
        if name=="turn" and index in (9,10,12,13):
            continue
        if any(value<1 or value>99 for value in point):
            raise ValueError("关节超出画幅，请把手脚移回或减小旋转角度")
    return dict(preset=name,rig=rig,yaw=yaw,pitch=pitch,points=points)


def direction(control):
    if not control or "rig" not in control:
        return None
    yaw,pitch=control["yaw"],control["pitch"]
    side="右" if yaw>0 else "左"
    english="right" if yaw>0 else "left"
    if abs(yaw)>=155:
        chinese,phrase,tag="人物背对镜头，后脑与背部朝向观者","seen from behind with the back facing the viewer","from behind"
    elif abs(yaw)>=115:
        chinese,phrase,tag=f"身体背向镜头，朝画面{side}侧转身",f"rear three-quarter view turned toward the {english}","from behind"
    elif abs(yaw)>=65:
        chinese,phrase,tag=f"人物朝画面{side}侧，侧面轮廓清晰",f"in profile facing {english}","profile"
    elif abs(yaw)>=18:
        chinese,phrase,tag=f"身体斜向画面{side}侧",f"in three-quarter view facing {english}","three-quarter view"
    else:
        chinese,phrase,tag="正面朝向观者","facing the viewer","front view"
    if pitch>=12:
        chinese+="，镜头从下往上拍"
        phrase+=", viewed from below"
        tag+=", low angle"
    elif pitch<=-12:
        chinese+="，镜头从上往下拍"
        phrase+=", viewed from above"
        tag+=", high angle"
    return ("三维朝向",chinese,phrase,tag)

def _camera(pitch):
    if type(pitch) not in (float, int) or not -40 <= pitch <= 40:
        raise ValueError("请重设三维视角")
    return "low" if pitch >= 12 else "high" if pitch <= -12 else "eye"


MAX_ACTORS = 6
LINKS = {
    "pat": ("轻抚头顶", "patting the head of"),
    "patted": ("被轻抚头顶", "being patted on the head by"),
    "talk": ("交谈", "talking with"),
    "gaze": ("对视", "making eye contact with"),
    "highfive": ("掌心紧贴击掌", "high-fiving with palms pressed firmly together"),
    "hands": ("牵手", "holding hands with"),
    "show": ("指向星空", "pointing to the stars"),
}


def _cell(figure):
    horizontal, vertical = figure["x"], figure["y"]
    if horizontal < 33:
        side, word = "左侧", "left"
    elif horizontal > 67:
        side, word = "右侧", "right"
    else:
        side, word = "中央", "center"
    if vertical < 40:
        side, word = "上方"+side, "upper "+word
    elif vertical > 60:
        side, word = "下方"+side, "lower "+word
    return side,word


def position(figure, figures=()):
    side,word=_cell(figure)
    nearby=[person for person in figures if _cell(person)==(side,word)]
    if len(nearby)<2:
        return side,word
    width=max(item["x"] for item in nearby)-min(item["x"] for item in nearby)
    height=max(item["y"] for item in nearby)-min(item["y"] for item in nearby)
    axis="layer" if max(width,height)<6 else "x" if width>=height else "y"
    ordered=sorted(nearby,key=lambda item:(item[axis],item["layer"]))
    index=ordered.index(figure)
    if len(nearby)==2:
        suffix,detail={"x":(("偏左","left"),("偏右","right")),
                       "y":(("偏上","upper"),("偏下","lower")),
                       "layer":(("后方","back"),("前方","front"))}[axis][index]
        return side+suffix,word+"-"+detail
    origin,direction={"x":("左","left"),"y":("上","top"),"layer":("后","back")}[axis]
    return f"{side}从{origin}数第{index+1}位",f"{word}, {index+1} from {direction}"


def _cast(form, raw):
    entries=raw.get("figures")
    count=form["people"]
    if set(raw)!={"figures"} or not isinstance(entries,list) or len(entries)!=count:
        raise ValueError("人偶数量与画面人数不符，请重新应用骨架")
    if form["character"]:
        raise ValueError("多人骨架不能挂单人物 LoRA")
    if form["size"]!="1152x896":
        raise ValueError("多人骨架需要 1152 × 896 横幅")
    ids=[chr(65+index) for index in range(count)]
    controls=[]
    for slot,figure in enumerate(entries):
        if not isinstance(figure,dict) or not isinstance(figure.get("preset"),str) or figure["preset"] not in PRESETS:
            raise ValueError("请重选人偶姿态")
        if set(figure)-{"rig","preset","yaw","pitch","id","x","y","scale","layer","link","target"}:
            raise ValueError("人偶含未识别字段")
        core={key:figure.get(key) for key in ("rig","preset","yaw","pitch")}
        control=_project(form,core,figure["preset"])
        if controls and control["pitch"]!=controls[0]["pitch"]:
            raise ValueError("多人需要共享镜头俯仰")
        identity=figure.get("id",ids[slot])
        if identity!=ids[slot]:
            raise ValueError("角色编号和人偶顺序不符")
        horizontal=figure.get("x",(slot+.5)*100/count)
        vertical=figure.get("y",50)
        scale=figure.get("scale",min(1,2.5/count))
        layer=figure.get("layer",slot)
        if (type(layer)!=int or not 0<=layer<count or
                any(type(value) not in (int,float) or not low<=value<=high
                    for value,low,high in ((horizontal,5,95),(vertical,8,92),(scale,.32,1.25)))):
            raise ValueError("人偶位置、大小或层级超出范围")
        link=figure.get("link","")
        target=figure.get("target","")
        if not isinstance(link,str) or link not in ("",*LINKS) or (link and link!="show" and
                (target not in ids or target==identity)):
            raise ValueError("请指定有效的另一位互动对象")
        control.update(id=identity,x=horizontal,y=vertical,scale=scale,layer=layer,link=link,
                       target=target if link and link!="show" else "")
        turn=control["preset"]=="turn"
        factor=scale*(.68 if turn else 1)
        projected=[]
        for point in control["points"]:
            if point is None:
                projected.append(None)
                continue
            left=horizontal+(point[0]-50)*.5*factor
            top=vertical+((point[1]*7.68*factor)-(348 if turn else 384)*scale)/8.96
            if not 0<=left<=100 or not 0<=top<=100:
                raise ValueError(f"人偶 {identity} 超出画幅，请移动或缩小")
            projected.append([round(left,4),round(top,4)])
        control["points"]=projected
        controls.append(control)
    for item in controls:
        if item["link"] in ("pat","patted"):
            partner=controls[ids.index(item["target"])]
            if partner["target"]!=item["id"] or {partner["link"],item["link"]}!={"pat","patted"}:
                raise ValueError("摸头动作需要一方抬手、另一方接受")
    if len({item["layer"] for item in controls})!=count:
        raise ValueError("请重新设置前后顺序")
    for index,actor in enumerate(controls):
        for other in controls[:index]:
            if math.dist(actor["points"][0],other["points"][0])<3*min(actor["scale"],other["scale"]):
                raise ValueError("两位人物的头部几乎完全重合，请稍微错开")
    form.update(pose="",framing="full",angle=_camera(controls[0]["pitch"]),interaction="")
    return dict(preset="pair" if count==2 else "group",figures=controls,
                points=[figure["points"] for figure in sorted(controls,key=lambda item:item["layer"])])


def describe_figure(figure):
    view=direction(figure)
    chinese,english=(view[1].split("，镜头")[0],view[2].split(", viewed")[0]) if view else ("自然站立","standing naturally")
    action,phrase={"standing":("自然站立","standing"),
                   "turn":("回眸","looking back") if 65<=abs(figure.get("yaw",0))<155 else ("自然转身","turning"),
                   "waving":("右手挥手","waving with the right hand"),
                   "wave_right":("左手挥手","waving with the left hand")}[figure["preset"]]
    if "rig" in figure:
        baseline=preset(figure["preset"])
        if any(math.dist(point,[baseline[index][0]*.75,baseline[index][1],0])>.05
               for index,point in enumerate(figure["rig"])):
            positions=[]
            names=[]
            for wrist,shoulder,side,word in ((4,2,"右","right"),(7,5,"左","left")):
                hand=figure["rig"][wrist]
                level=hand[1]-figure["rig"][shoulder][1]
                location,label=("高举","raised") if level<0 else ("抬至胸前","at chest height") if level<16 else ("自然垂下","lowered")
                positions.append(side+"手"+location)
                names.append(word+" hand "+label)
            action,phrase="，".join(positions),", ".join(names)
    if figure.get("link")=="show":
        action,phrase="抬手指向星空","pointing up at the stars"
    return chinese+"，"+action, english+", "+phrase


def proportion_note(figures):
    def foot_y(figure):
        points = figure.get("points") or ()
        feet = [points[i][1] for i in (10, 13) if i < len(points) and points[i] is not None]
        return max(feet) if feet else figure.get("y", 50) + 33.4 * figure.get("scale", 1.0)
    foot_ys = [foot_y(item) for item in figures]
    scales = [item.get("scale", 1.0) for item in figures]
    foot_span = max(foot_ys) - min(foot_ys)
    scale_ratio = max(scales) / max(0.01, min(scales))
    if foot_span <= 4.0 and scale_ratio <= 1.08:
        if len(figures) == 2:
            return ("两人站在同一水平地面，身高与身形大小协调一致，无前后错位放大或缩小",
                    "Both stand on the same ground plane at matching scale")
        return ("所有人物站在同一水平地面，身高与身形大小协调一致，无前后错位放大或缩小",
                "All figures stand on the same ground plane at matching scale")
    if foot_span <= 4.0:
        tall_fig = max(figures, key=lambda item: item.get("scale", 1.0))
        short_fig = min(figures, key=lambda item: item.get("scale", 1.0))
        tall_zh, tall_en = position(tall_fig, figures)
        short_zh, short_en = position(short_fig, figures)
        return (f"人物脚底落在同一水平地面，{tall_zh}身形更高大，{short_zh}身形略矮小，身高比例明确自然",
                f"Same ground plane, {tall_en} figure taller than {short_en} figure")
    near_fig = max(figures, key=foot_y)
    far_fig = min(figures, key=foot_y)
    near_zh, near_en = position(near_fig, figures)
    far_zh, far_en = position(far_fig, figures)
    return (f"画面具有清晰前后景深，{near_zh}位于较近前景、身形略大，{far_zh}位于较远后景、身形略小，各自立足对应地面透视",
            f"Clear depth: {near_en} closer and larger, {far_en} farther back smaller")


def writing_hint(control):
    figures=control.get("figures",[control])
    labels=[f"画面{position(item,figures)[0]}（{item['id']}）" for item in figures] if len(figures)>1 else ["主体"]
    angle={"low":"仰视","eye":"平视","high":"俯视"}[_camera(figures[0].get("pitch",0))]
    frame="大腿以上" if control["preset"]=="turn" else "全身"
    rows=[f"已应用骨架：{len(figures)}人，{frame}，{angle}。以编号对应身份，按实际站位构图，左右手按人物自身区分。"]
    for label,figure in zip(labels,figures):
        rows.append(label+"："+describe_figure(figure)[0]+"。")
    for item in control.get("figures",[]):
        if item.get("link")=="pat":
            rows.append(f"{item['id']}轻抚{item['target']}的头顶，不对调动作。")
        elif item.get("link") and item["link"]!="patted":
            rows.append(item["id"]+("与"+item["target"] if item["target"] else "")+LINKS[item["link"]][0]+"。")
    if len(figures)>1:
        rows.append(proportion_note(figures)[0]+"。")
    return "".join(rows)


def validate(form, raw):
    if raw is None:
        return None
    if not isinstance(raw,dict) or form["writing"] not in ("lexicon","web","api"):
        raise ValueError("请选择点选词库、网页写稿或 API 写稿后使用骨架")
    if form["complex"]:
        raise ValueError("骨架仅支持普通场景，请关闭复杂场景")
    if form["style"] or form["remap_lora"]:
        raise ValueError("骨架不与画风 LoRA、额外转换叠加")
    if form["people"]>1:
        control=_cast(form,raw)
    else:
        control=_single(form,raw)
    if form["angle"]!="low" and form["mix"].get("space")=="low_view":
        raise ValueError("请移除仰视空间词后再应用平视骨架")
    return control


def _validate_legacy_points(name, points):
    if not isinstance(points, list) or len(points) != len(BODY):
        raise ValueError("骨架关键点数量错误")
    baseline = preset(name)
    for index, point in enumerate(points):
        if name == "turn" and index in (9, 10, 12, 13):
            if point != baseline[index]:
                raise ValueError("回眸骨架不支持调整画幅边缘的腿部")
            continue
        if not isinstance(point, list) or len(point) != 2 or not all(
                type(value) in (float, int) and 4 <= value <= 96 for value in point):
            raise ValueError("骨架关节超出画幅")
        reach = 7 if index in (3, 4, 6, 7) else 3 if index in (9, 10, 12, 13) else 0
        if math.dist(point, baseline[index]) > reach + 0.01:
            raise ValueError("骨架关节移动过远，请靠近原位或重置")
    for first, second in EDGES:
        def length(coords):
            return math.dist([(coords[first][0] - coords[second][0]) * 0.75, coords[first][1] - coords[second][1]], (0, 0))
        if not 0.79 <= length(points) / length(baseline) <= 1.21:
            raise ValueError("肢体比例异常，请把关节移近原位")
    if any(points[left][0] + 5 > points[right][0] for left, right in ((9, 12), (10, 13))):
        raise ValueError("膝踝交叉，请重置腿部姿态")
    return {"preset": name, "points": points}


def project_pose(raw):
    if not isinstance(raw, dict):
        raise ValueError("骨架数据格式无效")
    if "figures" in raw:
        entries = raw.get("figures")
        if not isinstance(entries, list) or not 2 <= len(entries) <= MAX_ACTORS:
            raise ValueError("多人骨架需包含 2 至 6 位人偶")
        temp = {"people": len(entries), "character": "", "size": "1152x896"}
        result = _cast(temp, raw)
        return {"preset": result["preset"], "points": result["points"], "figures": result["figures"], "people": len(entries)}
    name = raw.get("preset")
    if not isinstance(name, str) or name not in PRESETS:
        raise ValueError("请重新选择单人骨架")
    if "rig" in raw:
        result = _project(None, raw, name)
        return {"preset": result["preset"], "points": result["points"], "people": 1}
    if set(raw) != {"points", "preset"}:
        raise ValueError("请重新打开三维骨架面板")
    result = _validate_legacy_points(name, raw["points"])
    return {"preset": result["preset"], "points": result["points"], "people": 1}


def render_pose_png(raw, width=None, height=None):
    projected = project_pose(raw)
    if width is None or height is None:
        default_w, default_h = (1152, 896) if projected["people"] > 1 else (768, 1024)
        width = default_w if width is None else width
        height = default_h if height is None else height
    if type(width) is not int or type(height) is not int or not 256 <= width <= 2048 or not 256 <= height <= 2048:
        raise ValueError("导出骨架图尺寸需为 256 至 2048 之间的整数")
    content = png(projected["points"], width, height)
    return {
        "image": base64.b64encode(content).decode("ascii"),
        "filename": f"artdesk_pose_{width}x{height}.png",
        "width": width,
        "height": height,
    }


def _single(form, raw):
    name=raw.get("preset")
    if not isinstance(name,str) or name not in PRESETS:
        raise ValueError("请重新选择单人骨架")
    if "rig" not in raw and (set(raw)!={"points","preset"} or form["writing"]!="lexicon"):
        raise ValueError("请重新打开三维骨架面板")
    action="waving" if name=="wave_right" else name
    framing="thighs" if name=="turn" else "full"
    angle=_camera(raw["pitch"]) if "pitch" in raw else ("low" if name=="turn" else "eye")
    if form.get("creative"):
        form.update(pose=action,framing=framing,angle=angle)
    if form["pose"]!=action or form["size"] not in ("768x1024", "896x1152") or form["framing"]!=framing or form["angle"]!=angle:
        raise ValueError("动作、画幅或机位与单人骨架不符，请重新应用")
    if "rig" in raw:
        return _project(form,raw,name)
    return _validate_legacy_points(name, raw["points"])


def controls(control,width,height):
    result={control["image"]:png(control["points"],width,height)}
    if control.get("regions"):
        from . import regions
        extra=regions.masks(control["figures"],width,height)
        if list(extra)!=[row["mask"] for row in control["regions"]]:
            raise ValueError("区域与人物不一致，请重新编译")
        result.update(extra)
    return result


def package(packet):
    item = packet["recipe"]["skeleton"]
    files=controls(item,*packet["recipe"].get("base_size",packet["recipe"]["size"]))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("workflow.json",json.dumps(packet["graph"],ensure_ascii=False,indent=2))
        for filename,content in files.items():
            archive.writestr("input/"+filename,content)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def png(points, width, height):
    image = Image.new("RGB", (width,height))
    draw = ImageDraw.Draw(image)
    for group in (points if 2<=len(points)<=MAX_ACTORS else [points]):
        _draw_stick(draw,group,width,height)
    buf = io.BytesIO()
    image.save(buf,format="PNG")
    return buf.getvalue()


def _draw_stick(draw,points,width,height):
    coords = [(round(point[0]*width/100), round(point[1]*height/100)) if point else None for point in points]
    radius = max(3, round(height/170))
    for index,(start,end) in enumerate(EDGES):
        if coords[start] is None or coords[end] is None:
            continue
        draw.line([coords[start],coords[end]],fill=tuple(round(value*0.62) for value in COLORS[index]),width=radius*2)
    for coord,color in zip(coords,COLORS):
        if coord is None:
            continue
        left,top=coord
        draw.ellipse((left-radius,top-radius,left+radius,top+radius),fill=color)


def _trace_unet_name(graph, link):
    seen = set()
    pending = [link]
    while pending:
        current = pending.pop()
        if not isinstance(current, (list, tuple)) or not current:
            continue
        node_id = str(current[0])
        if node_id in seen or node_id not in graph:
            continue
        seen.add(node_id)
        node = graph[node_id]
        if node.get("class_type") == "UNETLoader":
            return str(node.get("inputs", {}).get("unet_name", ""))
        upstream = node.get("inputs", {}).get("model")
        if upstream is not None:
            pending.append(upstream)
    return ""


def patch(graph, points, width, height, strength, *, adapter="moss_pose_lora", weight=None):
    if adapter not in ADAPTERS:
        raise ValueError("不支持的骨架适配器：" + str(adapter))
    chosen_weight = weight or ADAPTERS[adapter]["default_weight"]
    content = png(points, width, height)
    name = "artdesk_pose_" + hashlib.sha256(content).hexdigest()[:24] + ".png"
    number = max(int(key) for key in graph) + 1
    image_key, pose_key = str(number), str(number + 1)
    if adapter == "controlnet_openpose":
        samplers = [key for key, node in graph.items()
                    if node["class_type"] == "KSampler"
                    and graph[node["inputs"]["latent_image"][0]]["class_type"] == "EmptyLatentImage"]
        checkpoints = [key for key, node in graph.items() if node["class_type"] == "CheckpointLoaderSimple"]
        if len(samplers) != 1 or len(checkpoints) != 1:
            raise ValueError("SDXL OpenPose 骨架需要单段 SDXL 工作流")
        sampler = graph[samplers[0]]["inputs"]
        apply_key = str(number + 2)
        graph[image_key] = {"class_type": "LoadImage", "inputs": {"image": name}}
        graph[pose_key] = {"class_type": "ControlNetLoader", "inputs": {"control_net_name": chosen_weight}}
        graph[apply_key] = {
            "class_type": "ControlNetApplyAdvanced",
            "inputs": {
                "positive": sampler["positive"],
                "negative": sampler["negative"],
                "control_net": [pose_key, 0],
                "image": [image_key, 0],
                "vae": [checkpoints[0], 2],
                "strength": float(strength),
                "start_percent": 0.0,
                "end_percent": 0.85,
            },
        }
        sampler["positive"] = [apply_key, 0]
        sampler["negative"] = [apply_key, 1]
        return name, content
    if adapter == "anima_lllite_pose":
        samplers = [key for key, node in graph.items()
                    if node["class_type"] in ("KSampler", "AnimaFlowCorrectiveSampler")
                    and graph[node["inputs"]["latent_image"][0]]["class_type"] == "EmptyLatentImage"]
        if len(samplers) != 1:
            raise ValueError("Anima LLLite 骨架需要以 Anima 2.9B 为首段的工作流")
        sampler = graph[samplers[0]]["inputs"]
        if "anima-2.9b" not in _trace_unet_name(graph, sampler["model"]).lower():
            raise ValueError("Anima LLLite 骨架需要 Anima 2.9B 底模首段")
        apply_key = str(number + 2)
        graph[image_key] = {"class_type": "LoadImage", "inputs": {"image": name}}
        graph[pose_key] = {"class_type": "ModelPatchLoader", "inputs": {"name": chosen_weight}}
        graph[apply_key] = {
            "class_type": "AnimaLLLiteApply",
            "inputs": {
                "model": sampler["model"],
                "model_patch": [pose_key, 0],
                "image": [image_key, 0],
                "strength": float(strength),
                "start_percent": 0.0,
                "end_percent": 0.9,
            },
        }
        sampler["model"] = [apply_key, 0]
        return name, content
    samplers = {key: node["inputs"] for key, node in graph.items() if node["class_type"] == "KSampler"}
    first = [key for key, values in samplers.items() if graph[values["latent_image"][0]]["class_type"] == "EmptyFlux2LatentImage"]
    if len(samplers) != 2 or len(first) != 1:
        raise ValueError("骨架需要 MOSS SFT 双采工作流")
    sampler = samplers[first[0]]
    model = graph[sampler["model"][0]]
    if model["class_type"] != "UNETLoader" or "moss_image_sft" not in model["inputs"]["unet_name"].lower():
        raise ValueError("骨架需要未叠加其他控制的 MOSS SFT 首段")
    vaes = [node["inputs"]["vae"] for node in graph.values()
            if node["class_type"] == "VAEDecode" and node["inputs"]["samples"][0] == first[0]]
    if len(vaes) != 1:
        raise ValueError("无法确定首段 VAE")
    vae = vaes[0]
    graph[image_key] = {"class_type": "LoadImage", "inputs": {"image": name}}
    graph[pose_key] = {"class_type": "LoraLoaderModelOnly",
                       "inputs": dict(model=sampler["model"], lora_name=chosen_weight, strength_model=strength)}
    sampler["model"] = [pose_key, 0]
    for branch in ("positive", "negative"):
        key = sampler[branch][0]
        previous = graph[key]
        if previous["class_type"] != "CLIPTextEncode":
            raise ValueError("骨架需要标准 MOSS 文本编码")
        inputs = previous["inputs"]
        graph[key] = {"class_type": NODE, "inputs": {
            "clip": inputs["clip"], "prompt": inputs["text"], "vae": vae,
            "edit_format": "ai-toolkit", "images.image_0": [image_key, 0], "image_strength": 1.0}}
    return name, content


def upload(client, url, name, content):
    response = client.post(url+"/upload/image",files={"image":(name,content,"image/png")},data={"type":"input","overwrite":"false"})
    if not response.is_success:
        raise ValueError("本机 ComfyUI 未能接收控制图，请检查输入目录")
    result = response.json()
    if result.get("name")!=name or result.get("subfolder"):
        raise ValueError("控制图文件名冲突，请检查本机 ComfyUI 输入目录")
