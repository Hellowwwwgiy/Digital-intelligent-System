-- 关键业务查询：多表 JOIN、聚合统计、条件查询与索引验证
use lab2;

-- 1. 多表 JOIN：课程 + 授课教师 + 已选人数（前端课程卡片使用）
select c.id, c.code, c.title, u.display_name as teacher_name, c.capacity,
       count(e.student_id) as enrolled
from courses c
join users u on u.id = c.teacher_id
left join enrollments e on e.course_id = c.id and e.status = 'active'
group by c.id, c.code, c.title, u.display_name, c.capacity
order by c.id;

-- 2. 多表 JOIN：学生已选课程（选课表 -> 课程表 -> 教师表）
select c.code, c.title, u.display_name as teacher_name
from enrollments e
join courses c on c.id = e.course_id
join users u on u.id = c.teacher_id
where e.student_id = 3 and e.status = 'active'
order by c.id;

-- 3. 聚合统计：每门课的资料数量与可见性分布
select c.code, c.title, m.visibility, count(*) as material_count,
       round(sum(m.size_kb) / 1024, 2) as total_mb
from materials m
join courses c on c.id = m.course_id
group by c.code, c.title, m.visibility
order by c.code, m.visibility;

-- 4. 聚合统计：选课人数排行（含未选满课程）
select c.code, c.title, c.capacity, count(e.student_id) as enrolled,
       c.capacity - count(e.student_id) as remaining
from courses c
left join enrollments e on e.course_id = c.id and e.status = 'active'
group by c.code, c.title, c.capacity
order by enrolled desc;

-- 5. 条件查询：按关键字查某教师名下课程资料（JOIN + LIKE）
select m.id, m.title, m.file_type, m.size_kb, m.visibility, c.code
from materials m
join courses c on c.id = m.course_id
where c.teacher_id = 1 and m.title like '%Lecture%'
order by m.id;

-- 6. 权限视角：某学生可见的资料（已选课程的 course 资料 + 本人 private 资料）
select m.id, c.code, m.title, m.visibility, u.display_name as owner
from materials m
join courses c on c.id = m.course_id
join users u on u.id = m.owner_id
where (m.course_id in (select course_id from enrollments where student_id = 3 and status = 'active')
       and m.visibility = 'course')
   or (m.owner_id = 3 and m.visibility = 'private')
order by m.id;

-- 7. 检索审计：某学生最近的问答与引用来源
select q.id, q.course_id, q.backend, q.question, q.citations
from qa_logs q
where q.student_id = 3
order by q.id desc
limit 5;

-- 8. 索引验证：查看资料表的索引定义与实际执行计划
show index from materials;
explain select id from materials where course_id = 1 and visibility = 'course';
explain select course_id from enrollments where student_id = 3;
