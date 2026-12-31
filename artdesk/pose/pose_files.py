"""Exchange ArtDesk rigs or approximate articulated poses from OpenPose."""
import math

from . import skeleton


def from_keypoints(person):
    points=person.get("pose_keypoints_2d") if isinstance(person,dict) else None
    if not isinstance(points,list) or len(points) not in (54,75) or not all(
        type(value) in (float,int) and math.isfinite(value) and abs(value)<=100000 for value in points
    ):
        raise ValueError("请提供 OpenPose COCO 18 或 BODY_25 的 pose_keypoints_2d。")
    indices=range(18) if len(points)==54 else (0,1,2,3,4,5,6,7,9,10,11,12,13,14,15,16,17,18)
    joints=[points[slot*3:slot*3+3] for slot in indices]
    visible=[joint for joint in joints[:14] if joint[2]>.1]
    if len(visible)<5 or joints[1][2]<=.1:
        raise ValueError("可用关节过少或缺少颈部，无法定位人偶。")
    rig=[[left*.75,top,0] for left,top in skeleton.preset("standing")]
    for origin,end in ((2,3),(3,4),(5,6),(6,7),(8,9),(9,10),(11,12),(12,13)):
        start,end_point=joints[origin],joints[end]
        if min(start[2],end_point[2])<=.1:
            continue
        horizontal,vertical=end_point[0]-start[0],end_point[1]-start[1]
        length=math.hypot(horizontal,vertical)
        if not length:
            continue
        radius=math.hypot((skeleton.BODY[origin][0]-skeleton.BODY[end][0])*.75,skeleton.BODY[origin][1]-skeleton.BODY[end][1])
        rig[end]=[rig[origin][0]+horizontal*radius/length,rig[origin][1]+vertical*radius/length,0]
    hips=[joint for joint in (joints[8],joints[11]) if joint[2]>.1]
    ankles=[joint for joint in (joints[10],joints[13]) if joint[2]>.1]
    if ankles:
        foot_y=max(joint[1] for joint in ankles)
        span=max(1.0,foot_y-joints[1][1])
    elif hips:
        hip_y=sum(joint[1] for joint in hips)/len(hips)
        span=max(1.0,(hip_y-joints[1][1])*2.4)
        foot_y=joints[1][1]+span
    else:
        span=0.0
        foot_y=joints[1][1]
    return dict(preset="standing",rig=rig,yaw=0,pitch=0),joints[1][0],span,foot_y


def load(document):
    if not isinstance(document,dict):
        raise ValueError("请导入单帧骨架 JSON。")
    source=document.get("format")=="artdesk-pose-v1"
    if source:
        pose=document.get("pose")
        if not isinstance(pose,dict):
            raise ValueError("不是有效的画笺骨架。")
    else:
        people=document.get("people")
        if not isinstance(people,list) or not 1<=len(people)<=skeleton.MAX_ACTORS:
            raise ValueError("请选择画笺骨架或包含 1 至 6 人的 OpenPose JSON。")
        actors=[from_keypoints(person) for person in people]
        if len(actors)==1:
            pose=actors[0][0]
        else:
            count=len(actors)
            xs=[item[1] for item in actors]
            x_min,x_max=min(xs),max(xs)
            order=sorted(range(count),key=lambda index:actors[index][1])
            spans=[item[2] for item in actors if item[2]>0]
            ref_span=max(spans) if spans else 0.0
            base_scale=min(.88,2.55/count)
            feet=[item[3] for item in actors if item[2]>0]
            max_foot=max(feet) if feet else 0.0
            placed={}
            min_gap=max(10.0,min(22.0,66.0/count))
            for rank,index in enumerate(order):
                if x_max-x_min>1e-3:
                    pos_x=16.0+(xs[index]-x_min)/(x_max-x_min)*68.0
                else:
                    pos_x=100*(rank+.5)/count
                if rank>0:
                    prev_x=placed[order[rank-1]]
                    if pos_x-prev_x<min_gap:
                        pos_x=min(84.0,prev_x+min_gap)
                placed[index]=round(pos_x,2)
            # Re-center if clamped to right edge
            if placed[order[-1]]==84.0:
                for rank in range(count-2,-1,-1):
                    cur,nxt=placed[order[rank]],placed[order[rank+1]]
                    if nxt-cur<min_gap:
                        placed[order[rank]]=round(max(16.0,nxt-min_gap),2)
            figures=[]
            for index,item in enumerate(actors):
                span,foot_y=item[2],item[3]
                if ref_span>0 and span>0:
                    scale=round(max(.45,min(.90,base_scale*span/ref_span)),2)
                    foot_delta=(max_foot-foot_y)/ref_span*55.0
                    min_y=max(32.0,38.0*scale+2.0)
                    max_y=min(66.0,98.0-34.0*scale)
                    pos_y=round(max(min_y,min(max_y,50.0+(base_scale-scale)*33.4-foot_delta)),2)
                else:
                    scale=round(base_scale,2)
                    pos_y=50.0
                figures.append(dict(item[0],id=chr(65+index),x=placed[index],
                                    y=pos_y,scale=scale,layer=index,link="",target=""))
            pose={"figures":figures}
    if "figures" in pose:
        people=pose["figures"]
        if not isinstance(people,list) or not 2<=len(people)<=skeleton.MAX_ACTORS:
            raise ValueError("画笺多人骨架只支持 2 至 6 人。")
        control=skeleton._cast(dict(people=len(people),character="",size="1152x896"),pose)
        pose={"figures":[{key:actor[key] for key in ("id","preset","rig","yaw","pitch","x","y","scale","layer","link","target")}
                         for actor in control["figures"]]}
    else:
        preset=pose.get("preset")
        if not isinstance(preset,str) or preset not in skeleton.PRESETS:
            raise ValueError("未知的人偶姿态。")
        skeleton._project({},pose,preset)
    note="已读取画笺三维姿态。" if source else "已近似还原四肢方向，二维文件不含纵深，缺失关节采用站姿。"
    return {"pose":pose,"message":note+"请核对人物编号，再点应用骨架。"}
