// Offline SIMDIS playback of the #Tulpar extension written by viewer.simdis.
// The local metric plane keeps all tracks in view without a terrain provider.
#include <simCore/Common/Version.h>
#include <simVis/View.h>
#include <simVis/Viewer.h>
#include <osg/Geometry>
#include <osg/Program>
#include <osg/Shader>
#include <osg/MatrixTransform>
#include <osgDB/ReadFile>
#include <osgDB/WriteFile>
#include <osgText/Text>
#include <osgViewer/GraphicsWindow>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <numbers>
#include <sstream>
#include <stdexcept>
#include <thread>

namespace {
using namespace std;
using V = osg::Vec3;
using Color = osg::Vec4;
constexpr float pi = numbers::pi_v<float>;
constexpr int width = 1360, height = 768;
const Color white(0.94,0.97,1,1), faded(.58,.68,.76,1), dark(.04,.085,.14,1),
    cyan(.31,.83,1,1), green(.23,.91,.62,1), red(1,.3,.34,1), gold(1,.77,.29,1);
const map<string, Color> colors{
    {"white",white}, {"green",green}, {"yellow",Color(1,.93,.25,1)}, {"orange",Color(1,.56,.15,1)},
    {"red",red}, {"A",cyan}, {"B",gold}, {"C",Color(.78,.65,1,1)}};

struct Point { float x,y,z,heading; };
struct Route { float x,y; bool accepted; };
struct Zone { string name; float x,y,r,start,end; };
template<class T> using Series = map<double,T>;
template<class T> const T* latest(const Series<T>& data, double at) {
    auto it = data.upper_bound(at);
    return it == data.begin() ? nullptr : &prev(it)->second;
}
struct Track {
    string name,kind,group;
    Series<Point> points;
    Series<string> rings;
    Series<Route> routes;
};
struct Replay {
    string run,observer;
    double end = 0;
    map<int,Track> tracks;
    map<pair<int,int>,Series<bool>> links;
    vector<pair<string,double>> marks;
    vector<Zone> zones;
    float xmin=1e9, xmax=-1e9, ymin=1e9, ymax=-1e9;

    explicit Replay(const filesystem::path& source) {
        ifstream file(source);
        if (!file) throw runtime_error("ASI open failed");
        string line;
        while (getline(file,line)) {
            if (!line.starts_with("#Tulpar")) continue;
            istringstream in(line.substr(7));
            string key,s;
            double t = 0;
            int i = 0, j = 0;
            in >> key;
            if (key=="Run") in >> quoted(run) >> quoted(observer) >> end;
            else if (key=="Bookmark") {
                in >> s >> t;
                marks.emplace_back(s,t);
            } else if (key=="Platform") {
                in >> i;
                auto& p=tracks[i];
                in >> quoted(p.name) >> quoted(p.kind) >> quoted(p.group);
            } else if (key=="Point") {
                Point p{};
                in >> i >> t >> p.x >> p.y >> p.z >> p.heading;
                tracks.at(i).points[t]=p;
                xmin=min(xmin,p.x); xmax=max(xmax,p.x);
                ymin=min(ymin,p.y); ymax=max(ymax,p.y);
            } else if (key=="Ring") {
                in >> i >> t >> s;
                tracks.at(i).rings[t]=s;
            } else if (key=="Link") {
                bool up=false;
                in >> i >> j >> t >> up;
                links[{i,j}][t]=up;
            } else if (key=="Route") {
                Route r{};
                in >> i >> t >> r.x >> r.y >> r.accepted;
                tracks.at(i).routes[t]=r;
            } else if (key=="Zone") {
                Zone z{};
                in >> quoted(z.name) >> z.x >> z.y >> z.r >> z.start >> z.end;
                zones.push_back(z);
            }
            if (!in) throw runtime_error("Malformed #Tulpar"+key);
        }
        if (run.empty() || end<=0 || tracks.empty() || xmax<=xmin || ymax<=ymin)
            throw runtime_error("Incomplete scene");
    }
};

string stamp(double sec) {
    ostringstream s;
    s << setfill('0') << setw(2) << int(sec)/60 << ":" << setw(2) << int(sec)%60;
    return s.str();
}

struct Control : osgGA::GUIEventHandler {
    const Replay& data;
    double at, speed=4;
    bool playing=false;
    Control(const Replay& d,double t): data(d),at(clamp(t,0.,d.end)) {}
    bool handle(const osgGA::GUIEventAdapter& ev, osgGA::GUIActionAdapter&) override {
        using E=osgGA::GUIEventAdapter;
        if (ev.getEventType()!=E::KEYDOWN) return false;
        int k=ev.getKey();
        if (k>='1' && k<='6' && size_t(k-'1')<data.marks.size()) {
            at=data.marks[k-'1'].second;
            playing=false;
        } else if (k==' ') {
            if (at>=data.end) at=0;
            playing=!playing;
        } else if (k=='+' || k=='=' || k==E::KEY_KP_Add) speed=min(64.,speed*2);
        else if (k=='-' || k==E::KEY_KP_Subtract) speed=max(1.,speed/2);
        else if (k==E::KEY_Left || k==E::KEY_Right) at=clamp(at+(k==E::KEY_Left?-5:5),0.,data.end);
        else if (k==E::KEY_Home) at=0;
        else return false;
        return true;
    }
};

// Batch flat strokes and fills into one mesh. Labels and models have separate depth planes.
struct Canvas {
    osg::ref_ptr<osg::Group> root = new osg::Group;
    osg::ref_ptr<osg::Vec3Array> vertices = new osg::Vec3Array;
    osg::ref_ptr<osg::Vec4Array> ink = new osg::Vec4Array;
    Canvas() {
        root->getOrCreateStateSet()->setMode(GL_LIGHTING,osg::StateAttribute::OFF);
    }
    void tri(V a,V b,V c, Color col) {
        vertices->push_back(a); vertices->push_back(b); vertices->push_back(c);
        for (int k=0;k<3;++k) ink->push_back(col);
    }
    void line(V a,V b, Color col,float w=1,bool dash=false) {
        V d=b-a;
        float len=d.normalize();
        V n(-d.y()*w/2,d.x()*w/2,0);
        for (float f=0;f<len;f+=dash?13.f:len) {
            V p=a+d*f, q=dash ? a+d*min(f+8,len) : b;
            tri(p-n,q-n,q+n,col); tri(p-n,q+n,p+n,col);
        }
    }
    void circle(V a,float r,Color col,float w=0) {
        V prev=a+V(r,0,0);
        for (int k=1;k<=64;++k) {
            float angle=k*pi/32;
            V v=a+V(r*cos(angle),r*sin(angle),0);
            if (w) line(prev,v,col,w); else tri(a,prev,v,col);
            prev=v;
        }
    }
    void label(float x,float y,const string& text, float size=15, Color col=white) {
        static osg::ref_ptr<osgText::Font> font=osgText::readFontFile("C:/Windows/Fonts/segoeui.ttf");
        auto* str=new osgText::Text;
        if (font) str->setFont(font);
        str->setFontResolution(48,48);
        str->setCharacterSize(size);
        str->setPosition(V(x,y,40));
        str->setColor(col);
        str->setText(text,osgText::String::ENCODING_UTF8);
        str->setBackdropType(osgText::Text::OUTLINE);
        str->setBackdropColor(dark);
        auto* node=new osg::Geode;
        node->addDrawable(str);
        root->addChild(node);
    }
    void finish() {
        auto* geo=new osg::Geometry;
        geo->setVertexArray(vertices);
        geo->setColorArray(ink,osg::Array::BIND_PER_VERTEX);
        geo->addPrimitiveSet(new osg::DrawArrays(GL_TRIANGLES,0,vertices->size()));
        auto* node=new osg::Geode;
        node->addDrawable(geo);
        root->addChild(node);
    }
};

struct Scene {
    const Replay& data;
    float scale;
    map<string,osg::ref_ptr<osg::Node>> models;
    osg::ref_ptr<osg::Program> tint=new osg::Program;
    explicit Scene(const Replay& d):data(d),scale(min(960.f/(d.xmax-d.xmin),465.f/(d.ymax-d.ymin))) {
        // The SDK's legacy IVE materials use the fixed pipeline. Tint their silhouettes in GL3.
        tint->addShader(new osg::Shader(osg::Shader::VERTEX, R"(
            #version 330
            in vec4 osg_Vertex;
            uniform mat4 osg_ModelViewProjectionMatrix;
            void main() { gl_Position=osg_ModelViewProjectionMatrix*osg_Vertex; }
        )"));
        tint->addShader(new osg::Shader(osg::Shader::FRAGMENT, R"(
            #version 330
            uniform vec4 groupColor;
            out vec4 frag;
            void main() { frag=groupColor; }
        )"));
        auto* env=getenv("SIMDIS_SDK_FILE_PATH");
        if (!env) throw runtime_error("SIMDIS_SDK_FILE_PATH required");
        string base=string(env)+"/models/";
        models["UAV"]=osgDB::readNodeFile(base+"dragon_eye/dragon_eye.ive");
        models["USV"]=osgDB::readNodeFile(base+"USSV/ussv.ive");
        for (auto& [kind,model]:models)
            if (!model) throw runtime_error("Missing SDK model: "+kind);
    }
    V project(float x,float y) const {
        return V(550+(x-(data.xmin+data.xmax)/2)*scale,360+(y-(data.ymin+data.ymax)/2)*scale,0);
    }
    void draw(Canvas& c, const Control& control) const {
        double t=control.at;
        auto grid=Color(.075,.145,.205,1);
        for (int x=-9000;x<=9000;x+=1000)
            c.line(project(x,-5000),project(x,5300),grid);
        for (int y=-5000;y<=5000;y+=1000)
            c.line(project(-9000,y),project(9000,y),grid);
        c.line({1090,25,0},{1090,744,0},grid,2);
        c.label(32,713,"TULPAR",31,cyan);
        c.label(189,716,"SIMDIS    /    "+data.run,20);
        c.label(792,713,stamp(t),33);
        c.label(914,717,(control.playing?"Oynuyor   ":"Duraklatıldı   ")+to_string(int(control.speed))+"×",17,cyan);
        c.label(1116,718,"YER İMLERİ",18,cyan);
        for (size_t n=0;n<data.marks.size();++n) {
            const auto& [name,time]=data.marks[n];
            bool current=time<=t && (n+1==data.marks.size() || data.marks[n+1].second>t);
            c.label(1118,673-36*n,to_string(n+1)+"       "+name+"        "+stamp(time),19,current?gold:faded);
        }
        c.label(1116,424,"GÖZLEMCİ    "+data.observer,18,cyan);
        int y=384;
        for (const auto& [name,color]:vector<pair<string,Color>>{
            {"Trusted",green},{"Watch",colors.at("yellow")},{"Restricted",colors.at("orange")},
            {"Quarantined",red},{"Kendi platformu",white}}) {
            c.circle({1126,float(y+6),2},7,color,2);
            c.label(1146,y,name,16);
            y-=29;
        }
        c.label(1116,211,"KONTROLLER",18,cyan);
        c.label(1116,175,"Boşluk     Oynat / durdur",16);
        c.label(1116,144,"←  →       5 sn geri / ileri",16);
        c.label(1116,113,"+  −         Hız",16);
        c.label(1116,82,"Home      Başa dön",16);
        c.label(1116,51,"Esc          Kapat",16);
        c.line({36,677,2},{1050,677,2},grid,4);
        c.line({36,677,3},{float(36+1014*t/data.end),677,3},cyan,4);
        for (auto& mark:data.marks) c.circle({float(36+1014*mark.second/data.end),677,4},4,gold);
        c.label(38,32,"Grup A",16,colors.at("A"));
        c.label(126,32,"Grup B",16,colors.at("B"));
        c.label(214,32,"Grup C",16,colors.at("C"));
        c.label(358,32,"Wi-Fi",16,green);
        c.label(446,32,"Kesik köprü",16,red);
        c.label(589,32,"SATCOM",16,cyan);
        c.label(708,32,"Kesinti",16,faded);
        c.line({948,37,2},{948+1000*scale,37,2},white,2);
        c.label(962,48,"1 km",13);

        map<int,V> pos{{0,V(550,635,1)}};
        for (const auto& [i,tr]:data.tracks) {
            if (auto p=latest(tr.points,t)) pos[i]=project(p->x,p->y);
        }
        for (const auto& z:data.zones) if (z.start<=t && t<z.end) {
            auto a=project(z.x,z.y);
            c.circle(a,z.r*scale,Color(.32,.15,.08,1));
            c.circle(a,z.r*scale,colors.at("orange"),2);
            c.label(a.x()+z.r*scale+9,a.y()-5,z.name,16,colors.at("orange"));
        }
        for (const auto& [key,history]:data.links) {
            auto up=latest(history,t);
            auto [a,b]=key;
            if (!up || !pos.count(a) || !pos.count(b)) continue;
            bool sat=b==0;
            Color col=sat ? (*up?cyan:faded) : (*up?Color(.09,.38,.32,1):red);
            V offset(0,0,sat?2:(*up?1:3));
            c.line(pos[a]+offset,pos[b]+offset,col,sat?1.6f:(*up?1.f:2.8f),!*up);
        }
        c.label(562,632,"SUP-EP",16,cyan);
        c.circle(pos[0]+V(0,0,4),5,cyan);
        vector<V> placed;
        for (const auto& [i,tr]:data.tracks) {
            auto p=latest(tr.points,t);
            auto ring=latest(tr.rings,t);
            if (!p || !ring) continue;
            V a=pos.at(i);
            if (auto route=latest(tr.routes,t)) {
                auto b=project(route->x,route->y);
                Color col=route->accepted?green:gold;
                c.line(a+V(0,0,5),b+V(0,0,5),col,3,true);
                c.circle(b+V(0,0,6),5,col);
                c.label(790,632,tr.name+"    LSC    "+(route->accepted?"Kabul":"Ret"),17,col);
            }
            Color group=colors.at(tr.group);
            c.circle(a+V(0,0,6),14,dark);
            c.circle(a+V(0,0,7),14,colors.at(*ring),*ring=="red"?4:2);
            auto* model=models.at(tr.kind).get();
            auto bounds=model->getBound();
            float scaleModel=11.8f/bounds.radius();
            auto* node=new osg::MatrixTransform;
            node->setMatrix(osg::Matrix::translate(-bounds.center()) *
                osg::Matrix::scale(scaleModel,scaleModel,scaleModel) *
                osg::Matrix::rotate(-p->heading*pi/180.,V(0,0,1)) *
                osg::Matrix::translate(a+V(0,0,21)));
            auto* style=node->getOrCreateStateSet();
            style->setAttributeAndModes(tint,osg::StateAttribute::ON|osg::StateAttribute::OVERRIDE);
            style->addUniform(new osg::Uniform("groupColor",group));
            node->addChild(model);
            c.root->addChild(node);
            // Choose the closest label slot clear of other names and track markers.
            V tag=a+V(0,32,0);
            for (float dy:{0.f,27.f,-27.f,51.f,-51.f,75.f,-75.f}) {
                bool found=false;
                for (float dx:{54.f,-54.f,0.f}) {
                    V q=a+V(dx,dy,0);
                    auto hits=[&](V b){ return abs(q.x()-b.x())<62 && abs(q.y()-b.y())<24; };
                    if ((dx==0 && dy==0) || q.x()<40 || q.x()>1045 || any_of(placed.begin(),placed.end(),hits)) continue;
                    if (any_of(pos.begin(),pos.end(),[&](auto& it){return it.first!=i && hits(it.second);})) continue;
                    tag=q; found=true; break;
                }
                if (found) break;
            }
            placed.push_back(tag);
            if (tag.y()!=a.y()) c.line(a+V(0,0,5),tag+V(0,0,5),group);
            c.line(tag+V(-34,0,8),tag+V(29,0,8),dark,18);
            c.label(tag.x()-31,tag.y()-5,tr.name,16,group);
        }
        c.finish();
    }
};

struct Screenshot : osg::Camera::DrawCallback {
    mutable bool armed=false;
    osg::ref_ptr<osg::Image> image = new osg::Image;
    void operator()(osg::RenderInfo& info) const override {
        if (!armed) return;
        auto* vp=info.getCurrentCamera()->getViewport();
        image->readPixels(0,0,vp->width(),vp->height(),GL_RGB,GL_UNSIGNED_BYTE);
        armed=false;
    }
};
} // namespace

int main(int argc,char** argv) try {
    if (argc<2) throw runtime_error("usage: tulpar_simdis file.asi [--at seconds] [--capture DIR]");
    string capture;
    double start=0;
    for (int i=2;i<argc;i+=2) {
        if (i+1>=argc) throw runtime_error("Missing argument");
        string key=argv[i];
        if (key=="--at") start=stod(argv[i+1]);
        else if (key=="--capture") capture=argv[i+1];
        else throw runtime_error("Bad option: "+key);
    }
    Replay data(argv[1]);
    simCore::checkVersionThrow();
    osg::ref_ptr<simVis::Viewer> viewer=new simVis::Viewer(simVis::Viewer::WINDOWED,30,35,width,height);
    auto* composite=viewer->getViewer();
    composite->setThreadingModel(osgViewer::ViewerBase::SingleThreaded);
    auto* view=viewer->getMainView();
    view->setCameraManipulator(nullptr);
    auto* camera=view->getCamera();
    camera->setProjectionMatrixAsOrtho(0,width,0,height,1,200);
    camera->setViewMatrixAsLookAt({0,0,100},{0,0,0},{0,1,0});
    camera->setComputeNearFarMode(osg::CullSettings::DO_NOT_COMPUTE_NEAR_FAR);
    camera->setClearColor(dark);
    auto* window=dynamic_cast<osgViewer::GraphicsWindow*>(camera->getGraphicsContext());
    if (!window) throw runtime_error("SIMDIS graphics window missing");
    window->setWindowName("TULPAR / SIMDIS    "+data.run);
    osg::ref_ptr<Control> control=new Control(data,start);
    view->addEventHandler(control);
    osg::ref_ptr<Screenshot> shot=new Screenshot;
    camera->setFinalDrawCallback(shot);
    Scene scene(data);
    osg::ref_ptr<osg::Group> root=new osg::Group;
    view->setSceneData(root);
    composite->realize();
    if (!window->isRealized()) throw runtime_error("OpenGL window not realized");
    cout<<"RunId "<<data.run<<" / "<<data.tracks.size()<<" platforms / "<<data.observer<<endl;
    using Clock=chrono::steady_clock;
    auto last=Clock::now();
    double drawn=-1, oldSpeed=-1;
    bool oldPlay=false;
    int frames=0;
    while (!composite->done()) {
        auto now=Clock::now();
        if (control->playing) {
            control->at=min(data.end,control->at+chrono::duration<double>(now-last).count()*control->speed);
            if (control->at>=data.end) control->playing=false;
        }
        last=now;
        // 1 Hz samples plus subsecond SATCOM changes. Seeking always looks up recorded events.
        auto tick=floor(control->at*2);
        if (tick!=drawn || oldSpeed!=control->speed || oldPlay!=control->playing) {
            Canvas c;
            scene.draw(c,*control);
            root->removeChildren(0,root->getNumChildren());
            root->addChild(c.root);
            drawn=tick; oldSpeed=control->speed; oldPlay=control->playing;
        }
        shot->armed=!capture.empty() && ++frames>=5;
        viewer->frame();
        if (frames>=5) {
            filesystem::create_directories(capture);
            auto path=filesystem::path(capture)/("simdis-"+to_string(int(control->at))+".png");
            if (!shot->image->valid() || !osgDB::writeImageFile(*shot->image,path.string()))
                throw runtime_error("PNG capture failed");
            cout<<path<<endl;
            return 0;
        }
        this_thread::sleep_for(chrono::milliseconds(12));
    }
    return capture.empty()?0:1;
} catch (const std::exception& e) {
    std::cerr<<"SIMDIS: "<<e.what()<<std::endl;
    return 2;
}
